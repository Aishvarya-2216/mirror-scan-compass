"""Coordinate one bounded journey using the existing crawler and scanner."""

import base64
from random import Random

from ..crawler import document_url, internal_links, page_findings
from ..network import Budget, BudgetExceeded
from ..policy import Target
from ..scanner import browser_session, observe, open_page
from .behaviors import PERSONAS
from .controls import discover, reviewed_fixture
from .models import SimulationRequest, SimulationResult, Visit
from .session import ActionLimit, Session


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
                elif observation.status_code < 400:
                    try:
                        link = await persona.run(session)
                        if link:
                            budget.check_available()
                            next_url = session.follow(link)
                    except ActionLimit:
                        result.limits_reached.append("actions")
                    except BudgetExceeded:
                        pass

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
            if not next_url:
                break
            path.append(next_url)

    if budget.stopped_by:
        result.limits_reached.append(budget.stopped_by)
    result.requests_used = budget.requests
    result.response_bytes = budget.bytes_read
    return result
