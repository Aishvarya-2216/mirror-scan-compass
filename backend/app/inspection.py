"""A single passive document with a bounded settling window, no interaction."""

import asyncio
import base64

import httpx
from playwright.async_api import Browser, Error as BrowserError

from pydantic import BaseModel, Field

from .crawler import document_url, internal_links
from .detection.engine import default_engine
from .detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    VerificationStatus,
)
from .detection.signals import capture_signals
from .models import Edge, NavigationGraph, Node, PageObservation
from .portable_regression import (
    PortableTestSpec,
    render_combined_portable_spec,
    render_portable_playwright_spec,
)
from .readiness import ENTRY_WINDOW_MS, LINK_WINDOW_MS, Rendering, observe_rendering
from .redaction import redact_text, redact_url
from .regression.api import RegressionSuite, build_suite
from .network import MAX_REQUESTS, Budget
from .policy import Blocked, Target, origin
from .scanner import MAX_SETTLE_MS, browser_session, observe, open_page


class DependencySuggestion(BaseModel):
    origin: str
    resource_types: list[str]


class Inspection(BaseModel):
    page: PageObservation
    graph: NavigationGraph
    suite: RegressionSuite | None = None
    portable_specs: list[str] = Field(default_factory=list)
    combined_portable_spec: str | None = None
    mobile: bool
    screenshot_base64: str
    requests_used: int
    response_bytes: int
    blocked: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    findings: list[BugFinding] = Field(default_factory=list)
    failed_checks: list[str] = Field(default_factory=list)
    unsupported_checks: list[str] = Field(default_factory=list)
    approved_dependency_origins: list[str] = Field(default_factory=list)
    rendering: Rendering | None = None
    dependency_suggestions: list[DependencySuggestion] = Field(default_factory=list)


def passive_suite(page: PageObservation, findings: list[BugFinding]) -> RegressionSuite:
    """Narrow exports to assertions needing no user text, selectors or interaction."""
    supported = [
        finding
        for finding in findings
        if finding.verification == VerificationStatus.confirmed
        and finding.url == page.url
        and (
            finding.category == BugCategory.mobile_overflow
            or (
                finding.category == BugCategory.http_error
                and page.status_code >= 400
                and all(
                    e.data.get("url", page.url) == page.url for e in finding.evidence
                )
            )
        )
    ]
    return build_suite(supported, page.url)


async def inspect_root(
    target: Target, *, mobile: bool = False, generate_tests: bool = False,
    follow_links: bool = False, follow_redirects: bool = False,
    adaptive_rendering: bool = False, dependencies: tuple[Target, ...] = (),
    render_wait_ms: int = ENTRY_WINDOW_MS,
) -> Inspection:
    budget = Budget()
    limitations: list[str] = []
    failed_checks: list[str] = []
    unsupported_checks: list[str] = []
    blocked: list[str] = []
    suggestions: dict[str, set[str]] = {}
    findings: dict[str, BugFinding] = {}
    async with browser_session(target) as browser:
        observation, screenshot, root_findings, rendering = await _inspect_page(
            browser, target, budget, mobile, [], limitations, unsupported_checks, blocked,
            follow_redirects, adaptive_rendering, dependencies, render_wait_ms, suggestions,
        )
        findings.update((finding.fingerprint, finding) for finding in root_findings)
        start = document_url(target.url)
        entry_redirected = observation.url != redact_url(start)
        nodes = {start: Node(url=observation.url, depth=0, state="scanned", status_code=observation.status_code)}
        edges: list[Edge] = []

        def record_links(source: str, links: list[str]) -> None:
            for link in links:
                if link == start:
                    continue
                nodes.setdefault(link, Node(url=redact_url(link), depth=nodes[source].depth + 1))
                edge = Edge(source=nodes[source].url, target=nodes[link].url)
                if edge not in edges:
                    edges.append(edge)

        record_links(start, observation.internal_links)
        if follow_links:
            for link in list(nodes)[1:3]:
                node = nodes[link]
                try:
                    budget.check_available()
                    child = Target(target.check_request(link), target.address)
                    async with asyncio.timeout(5):
                        details, _, child_findings, _ = await _inspect_page(
                            browser, child, budget, mobile, [observation.url],
                            limitations, unsupported_checks, blocked, follow_redirects, adaptive_rendering,
                            dependencies, LINK_WINDOW_MS, suggestions,
                        )
                except (Blocked, BrowserError, httpx.HTTPError, OSError, TimeoutError) as exc:
                    node.state = "blocked" if isinstance(exc, Blocked) else "failed"
                    reason = str(exc) if isinstance(exc, Blocked) else "could not load within the inspection budget."
                    failed_checks.append(f"{node.url}: {reason}")
                    continue
                node.state = "scanned"
                node.status_code = details.status_code
                for finding in child_findings:
                    findings.setdefault(finding.fingerprint, finding)

    if budget.stopped_by:
        limitations.append(f"Stopped by the {budget.stopped_by} budget.")
    observation.internal_links = list(dict.fromkeys(map(redact_url, observation.internal_links)))
    portable_inputs: list[PortableTestSpec] = []
    if generate_tests and not target.url.query and not entry_redirected:
        for finding in root_findings:
            if finding.verification != VerificationStatus.confirmed:
                continue
            if finding.category == BugCategory.http_error and not all(
                item.data.get("url") == observation.url for item in finding.evidence
            ):
                continue
            if finding.category in {BugCategory.http_error, BugCategory.mobile_overflow}:
                portable_inputs.append(
                    PortableTestSpec(
                        finding_id=finding.fingerprint,
                        title=finding.title,
                        base_url=origin(target.url),
                        path=target.url.path or "/",
                        category=finding.category.value,
                        mobile=mobile,
                    )
                )
    suite = (
        passive_suite(observation, root_findings)
        if generate_tests and not target.url.query and not entry_redirected else None
    )
    if generate_tests and target.url.query:
        unsupported_checks.append("Test export for an entry URL with a query is unavailable.")
    if generate_tests and entry_redirected:
        unsupported_checks.append("To export a test, inspect the final entry URL directly.")
    assert screenshot is not None
    return Inspection(
        page=observation,
        graph=NavigationGraph(nodes=list(nodes.values()), edges=edges),
        mobile=mobile,
        suite=suite,
        portable_specs=[
            spec for item in portable_inputs
            if (spec := render_portable_playwright_spec(item)) is not None
        ],
        combined_portable_spec=render_combined_portable_spec(portable_inputs),
        screenshot_base64=base64.b64encode(screenshot).decode("ascii"),
        requests_used=budget.requests,
        response_bytes=budget.bytes_read,
        blocked=blocked[:MAX_REQUESTS],
        limitations=list(dict.fromkeys(limitations)),
        failed_checks=failed_checks,
        unsupported_checks=list(dict.fromkeys(unsupported_checks)),
        findings=list(findings.values()),
        approved_dependency_origins=[origin(item.url) for item in dependencies],
        rendering=rendering,
        dependency_suggestions=[
            DependencySuggestion(origin=site, resource_types=sorted(kinds))
            for site, kinds in suggestions.items()
        ],
    )


async def _inspect_page(
    browser: Browser, target: Target, budget: Budget, mobile: bool,
    parent_path: list[str], limitations: list[str],
    unsupported_checks: list[str], blocked: list[str], follow_redirects: bool,
    adaptive_rendering: bool, dependencies: tuple[Target, ...],
    render_wait_ms: int, suggestions: dict[str, set[str]],
) -> tuple[PageObservation, bytes | None, list[BugFinding], Rendering | None]:
    async with open_page(
        browser, target, budget, mobile=mobile, dependencies=dependencies,
        observe_dependencies=adaptive_rendering,
    ) as (page, network):
        rendering: Rendering | None = None

        async def observe_after_commit() -> None:
            nonlocal rendering
            rendering = await observe_rendering(page, network, render_wait_ms)

        if follow_redirects:
            await network.prepare_document()
        observation = await observe(
            page, network, crawl=True, settle_ms=500 if parent_path else MAX_SETTLE_MS,
            after_commit=observe_after_commit if adaptive_rendering else None,
        )
        observation = observation.model_copy(deep=True)
        if rendering is not None and rendering.load_event_ms is not None:
            observation.load_duration_ms = rendering.load_event_ms
        links = [
            link for link in internal_links(target, observation.internal_links)
            if link != document_url(httpx.URL(observation.url))
        ]
        observation.url = redact_url(document_url(httpx.URL(observation.url)))
        for request in observation.failed_requests:
            request.url = redact_url(request.url)
        observation.javascript_errors = [redact_text(err) for err in observation.javascript_errors]
        signals = await capture_signals(page, observation, device="mobile" if mobile else "desktop")
        screenshot = None if parent_path else await page.screenshot(type="png")
        target.check_request(page.url)
        incomplete = []
        if rendering is None and signals.loading and signals.loading.pending:
            incomplete.append("Loading was still in progress at capture.")
        if any(failure.status_code is None and "ERR_BLOCKED_BY_CLIENT" not in failure.error
               for failure in observation.failed_requests):
            reasons = rendering.reasons if rendering is not None else incomplete
            reasons.append("The browser failed to load one or more resources before receiving a usable response.")
        if rendering is None and not await page.evaluate("() => !!document.body?.innerText.trim()"):
            incomplete.append("No visible text at capture. Client rendering may be incomplete.")
        if rendering is not None:
            issues = [
                f"{count} {resource} request{'s' if count > 1 else ''} from {authority} · {reason}"
                for (resource, authority, reason), count in network.resource_issues.items()
            ]
            rendering.reasons.extend(issues[:8])
            if len(issues) > 8:
                rendering.reasons.append("See the resource evidence for additional failures.")
            if network.blocked and not issues:
                rendering.reasons.append("The browser attempted a resource blocked by the inspection policy.")
            if rendering.status == "settled" and rendering.reasons:
                rendering.status = "partial"
            incomplete.extend(rendering.reasons)
        elif network.blocked:
            incomplete.append("Requests were blocked by isolation. Rendering may be incomplete.")
        if target.url.host.endswith(".streamlit.app") or any(
            entry.startswith("WebSocket ·") for entry in network.blocked
        ):
            unsupported_checks.append("WebSocket-dependent checks are unavailable. Evidence covers the HTTP-rendered page.")
        # The entry has a dedicated rendering card. Record linked-page evidence in limitations.
        if rendering is None or parent_path:
            limitations.extend(f"{observation.url}: {message}" for message in incomplete)
        blocked.extend(network.blocked)
        for site, kinds in network.dependency_suggestions.items():
            if site in suggestions or len(suggestions) < MAX_REQUESTS:
                suggestions.setdefault(site, set()).update(kinds)
        findings = default_engine().run(
            DetectionInput(page=signals, persona="crawler", path=[*parent_path, observation.url])
        ).findings
        for finding in findings:
            if finding.category == BugCategory.network_failure or (
                incomplete and finding.category not in (BugCategory.http_error, BugCategory.broken_link)
            ):
                finding.verification = VerificationStatus.suspected
                finding.confidence = Confidence.low
        observation.internal_links = links
        return observation, screenshot, findings, rendering
