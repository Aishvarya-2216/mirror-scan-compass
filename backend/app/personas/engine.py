"""Coordinate one bounded journey using the existing crawler and scanner."""

import base64
from random import Random

from ..crawler import document_url, internal_links, page_findings
from ..detection.engine import default_engine
from ..detection.models import (
    DetectionInput,
    JourneySignals,
    RepeatedSignal,
)
from ..detection.signals import capture_signals
from ..detection.thresholds import STUCK_LOADING_MS
from ..network import Budget, BudgetExceeded
from ..policy import Target
from ..scanner import browser_session, observe, open_page
from .behaviors import PERSONAS
from .controls import discover, reviewed_fixture
from .models import SimulationRequest, SimulationResult, Visit
from .session import ActionLimit, Session

#: Actions whose repetition is worth reporting when they cause extra behaviour.
_REPEATABLE_ACTIONS = ("click", "tap")


def _collect_javascript_errors(result: SimulationResult) -> list[str]:
    return [
        error
        for visit in result.pages
        for error in visit.observation.javascript_errors
    ]


def _journey_signals(
    result: SimulationResult, planned: int, interruption: str | None
) -> JourneySignals:
    """Derive journey-level signals from the recorded action log."""
    counts: dict[str, int] = {}
    for action in result.actions:
        if action.kind in _REPEATABLE_ACTIONS:
            counts[action.target] = counts.get(action.target, 0) + 1

    duplicate_error = next(
        (
            error
            for error in _collect_javascript_errors(result)
            if "duplicate" in error.lower()
        ),
        None,
    )
    repeated = [
        RepeatedSignal(target=target, count=count, expected=1, error=duplicate_error)
        for target, count in counts.items()
        if count > 1
    ]
    steps = len(result.actions)
    return JourneySignals(
        completed=interruption is None,
        steps=steps,
        planned=max(steps, planned),
        interruption=interruption,
        repeated=repeated,
    )


def _apply_loading_evidence(observation, result: SimulationResult) -> None:
    """Promote a timed-out loading wait into a stuck-loading signal.

    A persona check that expected loading to finish within a timeout and failed
    is direct evidence the loading state never resolved.
    """
    timed_out = any(
        not check.passed and "within" in check.name.lower()
        for action in result.actions
        for check in action.checks
    )
    if not timed_out or observation.loading is None:
        return
    observation.loading.pending = True
    observation.loading.completed = False
    observation.loading.pending_ms = STUCK_LOADING_MS


async def simulate(target: Target, options: SimulationRequest) -> SimulationResult:
    persona = PERSONAS[options.persona]
    result = SimulationResult(
        persona=options.persona,
        seed=options.seed,
        max_actions=options.max_actions,
        latency_ms=persona.latency_ms,
    )
    budget = Budget()
    path = [document_url(target.url)]
    rng = Random(options.seed)
    detection_inputs: list[DetectionInput] = []
    interruption: str | None = None
    async with browser_session(target) as browser:
        # Phase 3 allows one reviewed follow-up document. It must use the
        # same IP and remaining budget, in a fresh context like a BFS visit.
        for visit in range(2):
            current = Target(target.check_request(path[-1]), target.address)
            async with open_page(browser, current, budget, mobile=persona.mobile) as (
                page,
                network,
            ):
                network.latency_ms = persona.latency_ms
                session = Session(page, network, [], path, result, rng)
                if visit == 0:
                    session.record("open", path[0])
                try:
                    observation = await observe(page, network, crawl=True)
                except BudgetExceeded:
                    interruption = "Resource budget was exhausted mid-journey."
                    break
                observation.internal_links = internal_links(
                    target, observation.internal_links
                )
                session.controls = await discover(
                    page, network, observation.internal_links
                )
                next_url = None
                if visit:
                    session.check("Linked page status", 200, observation.status_code)
                    if observation.status_code >= 400:
                        interruption = (
                            f"Follow-up page returned HTTP {observation.status_code}."
                        )
                elif observation.status_code < 400:
                    try:
                        link = await persona.run(session)
                        if link:
                            budget.check_available()
                            next_url = session.follow(link)
                    except ActionLimit:
                        result.limits_reached.append("actions")
                        interruption = "Action limit reached before the journey finished."
                    except BudgetExceeded:
                        interruption = "Resource budget was exhausted mid-journey."
                else:
                    interruption = (
                        f"Start page returned HTTP {observation.status_code}."
                    )

                png = await page.screenshot(type="png")
                target.check_request(page.url)
                viewport = page.viewport_size
                result.pages.append(
                    Visit(
                        observation=observation,
                        mode="reviewed_fixture"
                        if reviewed_fixture(page, network)
                        else "inspection_only",
                        controls=session.controls,
                        viewport={
                            "width": viewport["width"],
                            "height": viewport["height"],
                        }
                        if viewport
                        else {},
                        screenshot_base64=base64.b64encode(png).decode("ascii"),
                    )
                )
                result.findings.extend(page_findings(observation, path.copy()))

                # Phase 4: capture detector signals from the final page state.
                signals = await capture_signals(
                    page, observation, device="mobile" if persona.mobile else "desktop",
                    probe_focus=reviewed_fixture(page, network),
                )
                _apply_loading_evidence(signals, result)
                detection_inputs.append(
                    DetectionInput(
                        page=signals,
                        persona=options.persona,
                        path=path.copy(),
                        journey=_journey_signals(
                            result, options.max_actions, interruption
                        ),
                    )
                )
            if not next_url:
                break
            path.append(next_url)

    if budget.stopped_by:
        result.limits_reached.append(budget.stopped_by)
    result.requests_used = budget.requests
    result.response_bytes = budget.bytes_read
    result.bugs = default_engine().run_all(detection_inputs).findings
    return result
