"""A single passive document with a bounded settling window, no interaction."""

import asyncio
import base64
from dataclasses import dataclass, field
from contextlib import nullcontext
from urllib.parse import urlsplit, urlunsplit
from typing import Literal

import httpx
from playwright.async_api import Browser, Error as BrowserError, TimeoutError as BrowserTimeout

from pydantic import BaseModel, Field

from .accessibility import AccessibilityAudit, audit_accessibility
from .browser_state import BrowserMode, BrowserState
from .crawler import document_url
from .detection.engine import default_engine
from .detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    DetectionInput,
    Evidence,
    VerificationStatus,
)
from .detection.signals import apply_rendering_signals, capture_signals, observation_signals
from .models import Edge, NavigationGraph, Node, PageObservation
from .portable_regression import (
    PortableTestSpec,
    render_combined_portable_spec,
    render_portable_playwright_spec,
)
from .readiness import ENTRY_WINDOW_MS, REGRESSION_OBSERVATION_MS, Rendering, observe_rendering
from .redaction import redact_text, redact_url
from .scan_timing import EvidenceBudget, ScanTiming, TimingEntry
from .regression.api import RegressionSuite, build_suite
from .network import MAX_REQUESTS, Budget, BudgetExceeded, ResourceEvidence
from .policy import Blocked, Target, origin
from .scanner import HASH_ROUTE, MAX_SETTLE_MS, Device, browser_session, capture_viewport, observe, open_page
from .staging import StagingJourney, StagingPlan, run_reviewed_journey


class DependencySuggestion(BaseModel):
    origin: str
    resource_types: list[str]


MAX_DISCOVERED_ROUTES = 320
MAX_CRAWL_ROUTES = 24
MAX_PUBLIC_DEPTH = 3
MAX_ROUTE_IMAGE_BYTES = 384 * 1024
MAX_ENTRY_IMAGE_BYTES = 4 * 1024 * 1024
MAX_CRAWL_IMAGE_BYTES = 3 * 1024 * 1024
ACCESS_RESTRICTED_STATUS = frozenset({401, 403, 407, 429})
REVALIDATE_CONTROLS = frozenset({
    BugCategory.obstructed_control, BugCategory.keyboard_navigation, BugCategory.missing_accessible_name,
})
TARGET_RATE_LIMIT = "target rate limit"



def access_restricted(status: int, rendering: Rendering | None) -> bool:
    return status in ACCESS_RESTRICTED_STATUS or bool(
        rendering and (rendering.access_challenge or rendering.disposition == "authentication_required")
    )


def scoped_route(url: httpx.URL) -> str:
    if HASH_ROUTE.fullmatch(url.fragment.removeprefix("!")):
        return str(url)
    return document_url(url)


def route_label(address: str) -> str:
    url = httpx.URL(address)
    label = redact_url(address)
    if HASH_ROUTE.fullmatch(url.fragment.removeprefix("!")):
        return f"{label}#{url.fragment}"
    return label


def canonical_route(url: str) -> str:
    """Treat a site's /index.html document as its directory for crawl dedup."""
    parts = urlsplit(url)
    if parts.fragment:
        return url
    path = parts.path
    if path.endswith("/index.html"):
        path = path[: -len("index.html")] or "/"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


class RouteEvidence(BaseModel):
    url: str
    page: PageObservation
    rendering: Rendering | None
    requests: int
    response_bytes: int
    screenshot_jpeg: str | None = None
    accessibility: AccessibilityAudit | None = None


class Coverage(BaseModel):
    visited_pages: int
    discovered_pages: int
    page_limit: int
    depth_limit: int
    limits: list[str]
    settled_pages: int = 0
    complete: bool = False


class Reproduction(BaseModel):
    finding_id: str
    status: Literal["reproduced", "not_reproduced", "inconclusive"]
    reason: str


class Inspection(BaseModel):
    page: PageObservation
    graph: NavigationGraph
    suite: RegressionSuite | None = None
    portable_specs: list[str] = Field(default_factory=list)
    combined_portable_spec: str | None = None
    mobile: bool
    screenshot_base64: str
    screenshot_media_type: Literal["image/png", "image/jpeg"] = "image/png"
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
    coverage: Coverage | None = None
    staging_journey: StagingJourney | None = None
    accessibility: AccessibilityAudit | None = None
    device: Device = "desktop"
    browser_mode: BrowserMode = "passive"
    reproduction: list[Reproduction] = Field(default_factory=list)
    routes: list[RouteEvidence] = Field(default_factory=list)
    resume_token: str | None = None
    timings: list[TimingEntry] = Field(default_factory=list)
    request_limit: int | None = None
    response_byte_limit: int | None = None
    intercepted_requests: int | None = None
    asset_cache_hits: int | None = None
    asset_retries: int | None = None
    asset_recoveries: int | None = None
    document_retries: int | None = None
    document_recoveries: int | None = None
    scanner_peak_bytes: int | None = None


@dataclass
class CrawlCheckpoint:
    """Server-side state. Raw route addresses never come from a continuation request."""

    report: Inspection | None = None
    nodes: dict[str, Node] = field(default_factory=dict)
    paths: dict[str, list[str]] = field(default_factory=dict)
    entry_document: str | None = None
    truncated_graph: bool = False

    @property
    def has_pending(self) -> bool:
        return (
            any(node.state == "discovered" and node.depth <= MAX_PUBLIC_DEPTH for node in self.nodes.values())
            and sum(node.state != "discovered" for node in self.nodes.values()) < MAX_CRAWL_ROUTES
        )


def passive_candidates(
    page: PageObservation, findings: list[BugFinding], *, include_javascript: bool = False,
) -> list[BugFinding]:
    """Select repeatable assertions requiring no user input or interaction."""
    return [
        finding
        for finding in findings
        if finding.verification == VerificationStatus.confirmed
        and finding.url == page.url
        and (
            finding.category == BugCategory.mobile_overflow
            or (include_javascript and finding.category == BugCategory.javascript_exception)
            or (
                finding.category == BugCategory.http_error
                and page.status_code >= 400
                and all(
                    e.data.get("url", page.url) == page.url for e in finding.evidence
                )
            )
        )
    ]


async def inspect_root(
    target: Target, *, mobile: bool = False, generate_tests: bool = False,
    follow_links: bool = False, follow_redirects: bool = False,
    adaptive_rendering: bool = False, dependencies: tuple[Target, ...] = (),
    render_wait_ms: int = ENTRY_WINDOW_MS,
    max_pages: int = 3, max_depth: int = 1, deadline: float | None = None,
    resumed: asyncio.Event | None = None, staging_plan: StagingPlan | None = None,
    device: Device | None = None, check_accessibility: bool = False,
    checkpoint: CrawlCheckpoint | None = None,
    timing: ScanTiming | None = None,
    budget: Budget | None = None,
    browser_state: BrowserState | None = None,
) -> Inspection:
    device = device or ("mobile" if mobile else "desktop")
    if timing is not None:
        deadline = timing.work_deadline
    budget = budget if budget is not None else Budget()
    checkpoint = checkpoint if checkpoint is not None else CrawlCheckpoint()
    previous = checkpoint.report
    limitations = list(previous.limitations) if previous else []
    failed_checks = list(previous.failed_checks) if previous else []
    unsupported_checks = list(previous.unsupported_checks) if previous else []
    blocked = list(previous.blocked) if previous else []
    suggestions = {item.origin: set(item.resource_types) for item in previous.dependency_suggestions} if previous else {}
    findings = {finding.fingerprint: finding for finding in previous.findings} if previous else {}
    reproduction = list(previous.reproduction) if previous else []
    route_evidence = list(previous.routes) if previous else []
    image_bytes = sum(len(item.screenshot_jpeg or "") for item in route_evidence)
    page_limit = max_pages if follow_links else 1
    depth_limit = max_depth if follow_links else 0
    limits: set[str] = set()
    start = scoped_route(target.url)
    nodes = checkpoint.nodes
    paths = checkpoint.paths
    edges = list(previous.graph.edges) if previous else []
    edge_keys = {(edge.source, edge.target) for edge in edges}
    scanned_this_batch = 0
    candidates: list[tuple[str, PageObservation, list[BugFinding]]] = []
    entry_exportable = True
    if resumed is None:
        resumed = asyncio.Event()
        resumed.set()

    def record_links(source: str, links: list[str]) -> None:
        scanned_routes = {canonical_route(node.url) for node in nodes.values() if node.state != "discovered"}
        for link in links:
            if link == start or link == checkpoint.entry_document:
                continue
            if canonical_route(link) in scanned_routes:
                continue
            if link not in nodes:
                if len(nodes) >= MAX_DISCOVERED_ROUTES:
                    checkpoint.truncated_graph = True
                    break
                nodes[link] = Node(url=route_label(link), depth=nodes[source].depth + 1)
                paths[link] = [*paths[source], link]
            pair = nodes[source].url, nodes[link].url
            if pair not in edge_keys:
                edge_keys.add(pair)
                edges.append(Edge(source=pair[0], target=pair[1]))

    async with browser_session(target, timing=timing) as browser:
        if previous:
            observation, rendering = previous.page, previous.rendering
            journey, accessibility = previous.staging_journey, previous.accessibility
            root_image = previous.screenshot_base64
            root_media_type = previous.screenshot_media_type
        else:
            observation, screenshot, root_findings, rendering, journey, accessibility, entry_document = await _inspect_page(
                browser, target, budget, mobile, [], limitations, unsupported_checks, blocked,
                follow_redirects, adaptive_rendering, dependencies, render_wait_ms, suggestions,
                staging_plan=staging_plan, resumed=resumed,
                device=device, check_accessibility=check_accessibility, regression_observation=generate_tests,
                timing=timing, browser_state=browser_state,
                evidence_deadline=(
                    timing.work_deadline - min((page_limit - 1) * 2.5, timing.available() * 0.3)
                    if timing and depth_limit > 0 else deadline
                ),
            )
            root_image = base64.b64encode(screenshot).decode("ascii") if screenshot else ""
            root_media_type = "image/jpeg" if screenshot and screenshot.startswith(b"\xff\xd8\xff") else "image/png"
            if not root_image:
                limitations.append("The entry screenshot was unavailable within the evidence budget.")
            findings.update((finding.fingerprint, finding) for finding in root_findings)
            candidates.append((start, observation, root_findings))
            # The validated document address is the entry route too. Keep its exact
            # identity for later batches; report labels can contain redacted queries.
            checkpoint.entry_document = entry_document
            root_restricted = access_restricted(observation.status_code, rendering)
            nodes[start] = Node(
                url=observation.url, depth=0, status_code=observation.status_code,
                state="blocked" if root_restricted else "scanned",
            )
            paths[start] = [start]
            record_links(start, observation.internal_links)
            checkpoint.truncated_graph |= observation.route_discovery_limited
            scanned_this_batch = 1
            if observation.status_code == 429:
                limits.add(TARGET_RATE_LIMIT)

        attempted = sum(node.state != "discovered" for node in nodes.values())
        queue = [link for link, node in nodes.items() if node.state == "discovered"]
        index = 0
        if queue and not follow_links:
            limits.add("scope")
        while follow_links and index < len(queue):
            link = queue[index]
            index += 1
            node = nodes[link]
            if node.depth > depth_limit:
                limits.add("depth")
                continue
            if attempted >= MAX_CRAWL_ROUTES:
                limits.add("route capacity")
                break
            if scanned_this_batch >= page_limit:
                limits.add("pages")
                break
            remaining = deadline - asyncio.get_running_loop().time() - 0.8 if deadline else 15
            if remaining < 1.5:
                limits.add("time")
                break
            # Share the remaining batch with routes already queued at the selected depth.
            eligible_routes = sum(nodes[pending].depth <= depth_limit for pending in queue[index - 1:])
            remaining_slots = min(page_limit - scanned_this_batch, eligible_routes)
            route_window = min(remaining, max(3.0, remaining / remaining_slots))
            route_deadline = asyncio.get_running_loop().time() + route_window
            route_requests, route_bytes = budget.requests, budget.bytes_read
            try:
                budget.check_available()
                async with asyncio.timeout_at(route_deadline):
                    await resumed.wait()
                    available = route_deadline - asyncio.get_running_loop().time()
                    if available < 1:
                        raise TimeoutError
                    child = Target(target.check_request(link), target.address)
                    details, image, child_findings, child_rendering, _, child_audit, _ = await _inspect_page(
                        browser, child, budget, mobile, [nodes[item].url for item in paths[link][:-1]],
                        limitations, unsupported_checks, blocked, follow_redirects, adaptive_rendering,
                        dependencies, min(render_wait_ms, max(500, int(available * 1000))),
                        suggestions, device=device, check_accessibility=check_accessibility,
                        capture_screenshot=image_bytes < MAX_CRAWL_IMAGE_BYTES,
                        regression_observation=generate_tests, timing=timing, browser_state=browser_state,
                        evidence_deadline=route_deadline - 0.35,
                    )
            except BudgetExceeded:
                limits.add("resources")
                break
            except TimeoutError:
                limits.add("time")
                if deadline is not None and deadline - asyncio.get_running_loop().time() < 1.5:
                    break
                node.state = "failed"
                failed_checks.append(f"{node.url}: No document within the route time budget.")
            except (Blocked, BrowserError, httpx.HTTPError, OSError) as exc:
                node.state = "blocked" if isinstance(exc, Blocked) else "failed"
                reason = str(exc) if isinstance(exc, Blocked) else "The browser could not load the page."
                failed_checks.append(f"{node.url}: {reason}")
            else:
                route_restricted = access_restricted(details.status_code, child_rendering)
                node.state = "blocked" if route_restricted else "scanned"
                node.status_code = details.status_code
                rendered_image = base64.b64encode(image).decode("ascii") if image else None
                if rendered_image and image_bytes + len(rendered_image) <= MAX_CRAWL_IMAGE_BYTES:
                    image_bytes += len(rendered_image)
                else:
                    rendered_image = None
                    limitations.append(f"{node.url}: A page screenshot was unavailable within the evidence budget.")
                route_evidence.append(RouteEvidence(
                    url=node.url,
                    page=details.model_copy(update={"internal_links": list(dict.fromkeys(map(route_label, details.internal_links)))}),
                    rendering=child_rendering, screenshot_jpeg=rendered_image, accessibility=child_audit,
                    requests=budget.requests - route_requests, response_bytes=budget.bytes_read - route_bytes,
                ))
                candidates.append((link, details, child_findings))
                for finding in child_findings:
                    findings.setdefault(finding.fingerprint, finding)
                before = len(nodes)
                record_links(link, details.internal_links)
                checkpoint.truncated_graph |= details.route_discovery_limited
                if len(nodes) > before:
                    queue.extend(list(nodes)[before:])
                if details.status_code == 429:
                    limits.add(TARGET_RATE_LIMIT)
                    break
            scanned_this_batch += 1
            attempted += 1

        export_findings: list[BugFinding] = []
        if generate_tests:
            if target.url.query:
                entry_exportable = False
                unsupported_checks.append("Test export for an entry URL with a query is unavailable.")
            if observation.url != route_label(start):
                entry_exportable = False
                unsupported_checks.append("To export a test, inspect the final entry URL directly.")
            if previous and previous.suite:
                reproduced_ids = {
                    item.finding_id for item in reproduction if item.status == "reproduced"
                }
                export_findings.extend(finding for finding in findings.values() if finding.fingerprint in reproduced_ids)
            for address, observed_page, observed_findings in candidates:
                parsed = httpx.URL(address)
                if parsed.query or parsed.fragment or observed_page.url != route_label(address):
                    if address != start and observed_findings:
                        unsupported_checks.append(f"{observed_page.url}: Test export requires a direct, query-free document URL.")
                    continue
                eligible = passive_candidates(observed_page, observed_findings, include_javascript=adaptive_rendering)
                if not eligible:
                    if observed_findings:
                        unsupported_checks.append(f"{observed_page.url}: Findings lack a supported passive regression assertion.")
                    continue
                if not adaptive_rendering:
                    export_findings.extend(eligible)
                    continue
                if TARGET_RATE_LIMIT in limits:
                    reproduction.extend(Reproduction(
                        finding_id=finding.fingerprint, status="inconclusive",
                        reason="The site rate-limited the scan before verification.",
                    ) for finding in eligible)
                    continue
                child = Target(target.check_request(address), target.address)
                confirmed = await verify_passive(
                    browser, child, budget, mobile, device, follow_redirects, dependencies,
                    render_wait_ms, deadline, resumed, observed_page, eligible, timing=timing,
                )
                reproduction.extend(confirmed)
                ids = {item.finding_id for item in confirmed if item.status == "reproduced"}
                export_findings.extend(finding for finding in eligible if finding.fingerprint in ids)

    if check_accessibility and (
        accessibility is None or accessibility.status != "complete" or
        any(item.accessibility is None or item.accessibility.status != "complete" for item in route_evidence)
    ):
        limits.add("accessibility")
    if checkpoint.truncated_graph:
        limits.add("discovery")
    if timing is not None and timing.last_timeout:
        limits.add("time")
    if budget.stopped_by:
        limits.add("resources")
        limitations.append(f"Stopped by the {budget.stopped_by} budget.")
    observation = observation.model_copy(update={"internal_links": list(dict.fromkeys(map(route_label, observation.internal_links)))})
    portable_inputs: list[PortableTestSpec] = []
    if generate_tests:
        for finding in export_findings:
            if finding.verification != VerificationStatus.confirmed:
                continue
            if finding.category == BugCategory.mobile_overflow and device == "tablet":
                continue
            if finding.category in {BugCategory.http_error, BugCategory.mobile_overflow}:
                portable_inputs.append(
                    PortableTestSpec(
                        finding_id=finding.fingerprint,
                        title=finding.title,
                        base_url=origin(target.url),
                        path=urlsplit(finding.url).path or "/",
                        category=finding.category.value,
                        mobile=mobile,
                    )
                )
    suite = (
        build_suite(export_findings, observation.url)
        if generate_tests and (entry_exportable or export_findings)
        else None
    )
    visited_pages = sum(node.state == "scanned" for node in nodes.values())
    settled_pages = int(
        rendering is not None and rendering.status == "settled" and not access_restricted(observation.status_code, rendering)
    ) + sum(
        item.rendering is not None and item.rendering.status == "settled"
        and not access_restricted(item.page.status_code, item.rendering) for item in route_evidence
    )
    report = Inspection(
        page=observation,
        graph=NavigationGraph(nodes=list(nodes.values()), edges=edges),
        mobile=mobile,
        suite=suite,
        portable_specs=[
            spec for item in portable_inputs
            if (spec := render_portable_playwright_spec(item)) is not None
        ],
        combined_portable_spec=render_combined_portable_spec(portable_inputs),
        screenshot_base64=root_image,
        screenshot_media_type=root_media_type,
        requests_used=budget.requests + (previous.requests_used if previous else 0),
        response_bytes=budget.bytes_read + (previous.response_bytes if previous else 0),
        request_limit=budget.request_limit,
        response_byte_limit=budget.byte_limit,
        intercepted_requests=budget.intercepts if budget.request_limit is not None else None,
        asset_cache_hits=budget.cache_hits if budget.request_limit is not None else None,
        asset_retries=budget.asset_retries if budget.request_limit is not None else None,
        asset_recoveries=budget.asset_recoveries if budget.request_limit is not None else None,
        document_retries=budget.document_retries if budget.request_limit is not None else None,
        document_recoveries=budget.document_recoveries if budget.request_limit is not None else None,
        blocked=blocked[:MAX_REQUESTS],
        limitations=list(dict.fromkeys(limitations)),
        failed_checks=failed_checks,
        unsupported_checks=list(dict.fromkeys(unsupported_checks)),
        findings=list(findings.values()),
        approved_dependency_origins=[origin(item.url) for item in dependencies],
        rendering=rendering,
        coverage=Coverage(
            visited_pages=visited_pages, settled_pages=settled_pages,
            discovered_pages=len(nodes), page_limit=page_limit, depth_limit=depth_limit,
            limits=sorted(limits),
            complete=not limits and visited_pages == len(nodes) and visited_pages == settled_pages,
        ),
        staging_journey=journey,
        accessibility=accessibility, device=device, reproduction=reproduction, routes=route_evidence,
        dependency_suggestions=[
            DependencySuggestion(origin=site, resource_types=sorted(kinds))
            for site, kinds in suggestions.items()
        ],
    )
    checkpoint.report = report
    return report


async def verify_passive(
    browser: Browser, target: Target, budget: Budget, mobile: bool, device: Device,
    follow_redirects: bool, dependencies: tuple[Target, ...], render_wait_ms: int,
    deadline: float | None, resumed: asyncio.Event, observed_page: PageObservation,
    eligible: list[BugFinding], *, timing: ScanTiming | None = None,
) -> list[Reproduction]:
    remaining = deadline - asyncio.get_running_loop().time() - 0.8 if deadline else 8
    repeated: set[str] = set()
    complete = False
    reason = "The fresh context did not complete within the remaining scan budget."
    try:
        budget.check_available()
        if remaining < 1.5:
            raise TimeoutError
        async with asyncio.timeout(min(8.0, remaining)):
            await resumed.wait()
            page, _, findings, rendering, _, _, _ = await _inspect_page(
                browser, target, budget, mobile, [], [], [], [], follow_redirects, True,
                dependencies, render_wait_ms, {}, device=device, capture_screenshot=False, regression_observation=True,
                timing=timing,
            )
        if page.url == observed_page.url:
            repeated = {
                finding.fingerprint
                for finding in passive_candidates(page, findings, include_javascript=True)
            }
            complete = rendering is not None and rendering.status == "settled"
            reason = "The fresh context did not reach a settled rendering state."
        else:
            reason = "The fresh context navigated to a different URL."
    except (Blocked, BrowserError, httpx.HTTPError, OSError, TimeoutError):
        pass
    results = []
    for finding in eligible:
        if finding.fingerprint in repeated:
            results.append(Reproduction(
                finding_id=finding.fingerprint, status="reproduced",
                reason="The same signal was observed in a fresh browser context.",
            ))
        elif complete:
            results.append(Reproduction(
                finding_id=finding.fingerprint, status="not_reproduced",
                reason="The signal was absent from a settled repeat visit.",
            ))
        else:
            results.append(Reproduction(finding_id=finding.fingerprint, status="inconclusive", reason=reason))
    return results


async def _inspect_page(
    browser: Browser, target: Target, budget: Budget, mobile: bool,
    parent_path: list[str], limitations: list[str],
    unsupported_checks: list[str], blocked: list[str], follow_redirects: bool,
    adaptive_rendering: bool, dependencies: tuple[Target, ...],
    render_wait_ms: int, suggestions: dict[str, set[str]], *,
    staging_plan: StagingPlan | None = None, resumed: asyncio.Event | None = None,
    device: Device = "desktop", check_accessibility: bool = False,
    capture_screenshot: bool = True, regression_observation: bool = False,
    timing: ScanTiming | None = None, evidence_deadline: float | None = None,
    browser_state: BrowserState | None = None,
) -> tuple[
    PageObservation, bytes | None, list[BugFinding], Rendering | None,
    StagingJourney | None, AccessibilityAudit | None, str | None,
]:
    document_timeout = 5.0
    if timing is not None:
        document_timeout = max(5.0, min(30.0, timing.available() - 1.0))
    async with open_page(
        browser, target, budget, mobile=mobile, dependencies=dependencies,
        observe_dependencies=adaptive_rendering, device=device, timing=timing, browser_state=browser_state,
        document_timeout=document_timeout,
    ) as (page, network):
        rendering: Rendering | None = None
        evidence_limits: list[str] | None = [] if timing else None
        evidence = EvidenceBudget(
            timing, evidence_deadline if evidence_deadline is not None else timing.work_deadline,
            screenshot=capture_screenshot, accessibility=check_accessibility,
        ) if timing else None

        async def observe_after_commit() -> None:
            nonlocal rendering
            # Clamp the observation itself while leaving room for optional evidence.
            window = render_wait_ms
            if evidence:
                available = evidence.available()
                reserved = min(available * (0.40 if check_accessibility else 0.25), 5.0)
                window = min(window, max(0, int((available - reserved) * 1000)))
            async with timing.stage("render_readiness") if timing else nullcontext():
                rendering = await observe_rendering(
                    page, network, window,
                    minimum_ms=REGRESSION_OBSERVATION_MS if regression_observation else 0,
                    status_code=preflight_status or 200,
                    is_child_route=bool(parent_path),
                    regression_observation=regression_observation,
                )
            if timing and rendering.timed_out:
                timing.observation_timed_out()

        preflight_status: int | None = None
        preflight_started = asyncio.get_running_loop().time()
        if follow_redirects:
            try:
                async with timing.stage("document_fetch", limit=min(6, evidence.available())) if timing and evidence else nullcontext():
                    await network.prepare_document()
                if network.initial_response:
                    preflight_status = network.initial_response[0]
            except (TimeoutError, httpx.HTTPError, OSError):
                # Skip the redundant preflight: Chromium fetches the document
                # directly, so no route window is lost to a slow origin.
                network.initial_response = None
                network.document_url = str(target.url)
                limitations.append(
                    "The preflight document request failed or exceeded its budget; "
                    "the browser will fetch it directly."
                )
        fetch_ms = round((asyncio.get_running_loop().time() - preflight_started) * 1000)
        try:
            observation = await observe(
                page, network, crawl=True, settle_ms=500 if parent_path else MAX_SETTLE_MS,
                after_commit=observe_after_commit if adaptive_rendering else None,
                discover_hash_routes=adaptive_rendering, timing=timing, evidence_limits=evidence_limits, evidence_budget=evidence,
            )
        except (TimeoutError, BrowserTimeout):
            if timing is None or timing.last_timeout != "document_commit" or preflight_status is None:
                raise
            # The approved fetch already produced HTTP evidence. No browser
            # state is safe to infer if Chromium never committed the document.
            url = route_label(network.document_url)
            reason = "The scanner received the HTTP response, but Chromium did not commit the document in time."
            limitations.append(f"{url}: {reason}")
            observation = PageObservation(
                url=url, title="", status_code=preflight_status, internal_links=[],
                route_discovery_limited=True, javascript_errors=[], failed_requests=[],
                load_duration_ms=fetch_ms,
            )
            rendering = Rendering(
                status="incomplete", waited_ms=0, timed_out=True, load_event_ms=None, reasons=[reason],
            )
            blocked.extend(network.blocked)
            return observation, None, [], rendering, None, None, None
        screenshot = None
        if capture_screenshot:
            try:
                if evidence:
                    async with evidence.stage("screenshot"):
                        screenshot = await capture_viewport(
                            page, jpeg=bool(parent_path),
                            max_bytes=MAX_ROUTE_IMAGE_BYTES if parent_path else MAX_ENTRY_IMAGE_BYTES,
                            compact=bool(rendering and rendering.large_animated_surface),
                        )
                elif parent_path:
                    screenshot = await page.screenshot(type="jpeg", quality=55, timeout=2_500)
                    if len(screenshot) > MAX_ROUTE_IMAGE_BYTES:
                        screenshot = None
                else:
                    screenshot = await page.screenshot(type="png", timeout=3_000)
            except (BrowserError, TimeoutError, ValueError):
                if evidence_limits is not None:
                    evidence_limits.append("Screenshot capture did not finish within the browser evidence budget.")
        observation = observation.model_copy(deep=True)
        if rendering is not None:
            if rendering.load_event_ms is not None:
                observation.load_duration_ms = rendering.load_event_ms
            if not observation.title:
                observation.title = rendering.sampled_title
        links = []
        document = scoped_route(httpx.URL(observation.url))
        for candidate in observation.internal_links:
            try:
                link = scoped_route(target.check_request(candidate))
            except Blocked:
                continue
            if link != document:
                links.append(link)
        observation.url = route_label(document)
        for request in observation.failed_requests:
            request.url = redact_url(request.url)
        observation.javascript_errors = [redact_text(err) for err in observation.javascript_errors]
        try:
            async with evidence.stage("detector_signals") if evidence else nullcontext():
                signals = await capture_signals(page, observation, device=device)
        except TimeoutError:
            signals = observation_signals(observation, device=device)
            assert evidence_limits is not None
            evidence_limits.append("DOM evidence for layout and controls exceeded the browser evidence budget.")
        target.check_request(page.url)
        apply_rendering_signals(signals, rendering)
        incomplete = list(evidence_limits or [])
        if rendering is None and signals.loading and signals.loading.pending:
            incomplete.append("Loading was still in progress at capture.")
        if any(failure.status_code is None and not failure.policy_blocked and "ERR_BLOCKED_BY_CLIENT" not in failure.error
               for failure in observation.failed_requests):
            reasons = rendering.reasons if rendering is not None else incomplete
            reasons.append("The browser failed to load one or more resources before receiving a usable response.")
        if rendering is None and not await page.evaluate("() => !!document.body?.innerText.trim()"):
            incomplete.append("No visible text at capture. Client rendering may be incomplete.")
        if rendering is not None:
            rendering.resource_evidence = [
                ResourceEvidence(resource_type=resource, method=method, url=url, kind=kind, reason=reason, count=count)
                for (resource, method, url, kind, reason), count in network.resource_evidence.items()
            ]
            issues = [
                f"{count} {resource} request{'s' if count > 1 else ''} from {authority} · {reason}"
                for (resource, authority, reason), count in network.resource_issues.items()
            ]
            rendering.reasons.extend(incomplete + issues[:8])
            incomplete.clear()
            if len(issues) > 8:
                rendering.reasons.append("See the resource evidence for additional failures.")
            if network.blocked and not issues:
                rendering.reasons.append("The browser attempted a resource blocked by the inspection policy.")
            if observation.status_code == 401:
                rendering.disposition = "authentication_required"
                rendering.reasons.append("The document returned an authentication-required HTTP status.")
            elif observation.status_code in {403, 407, 429} or (
                network.blocked and (not rendering.resource_evidence or any(
                    item.kind in {"approval_required", "policy_restricted", "scanner_limit", "non_passive_method"}
                    for item in rendering.resource_evidence
                ))
            ):
                if rendering.disposition != "authentication_required":
                    rendering.disposition = "policy_restricted"
            elif rendering.reasons and rendering.disposition not in {"authentication_required", "policy_restricted"}:
                rendering.disposition = "incomplete"
            if rendering.status == "settled" and (rendering.reasons or rendering.disposition != "rendered"):
                rendering.status = "partial"
            incomplete.extend(rendering.reasons)
        elif network.blocked:
            incomplete.append("Requests were blocked by isolation. Rendering may be incomplete.")
        if any(
            entry.startswith("WebSocket ·") for entry in network.blocked
        ):
            unsupported_checks.append("WebSocket-dependent checks are unavailable. Evidence covers the HTTP-rendered page.")
        # The entry has a dedicated rendering card. Record linked-page evidence in limitations.
        if rendering is None or parent_path:
            limitations.extend(f"{observation.url}: {message}" for message in incomplete)
        if observation.links_nofollow:
            limitations.append(f"{observation.url}: Public route discovery was stopped by the page's nofollow directive.")
        blocked.extend(network.blocked)
        for site, kinds in network.dependency_suggestions.items():
            if site in suggestions or len(suggestions) < MAX_REQUESTS:
                suggestions.setdefault(site, set()).update(kinds)
        access_blocked = access_restricted(observation.status_code, rendering)
        engine = default_engine()
        path = [*parent_path, observation.url]
        findings = engine.run(DetectionInput(page=signals, persona="crawler", path=path)).findings
        control_candidates = {
            finding.fingerprint for finding in findings
            if finding.category in REVALIDATE_CONTROLS and finding.verification == VerificationStatus.confirmed
        }
        repeated: set[str] = set()
        if adaptive_rendering and rendering and rendering.status == "settled" and not access_blocked and control_candidates:
            allowance = min(0.8, evidence.available() * 0.2) if evidence else 0.8
            if allowance >= 0.35:
                # Spend only a small share of the remaining budget so the
                # independent accessibility audit still has time to run.
                try:
                    async with asyncio.timeout(allowance):
                        async with timing.stage("control_revalidation") if timing else nullcontext():
                            await asyncio.sleep(0.2)
                            repeat = await capture_signals(page, observation, device=device)
                            if repeat.loading and not repeat.loading.pending:
                                repeated = {
                                    finding.fingerprint for finding in
                                    engine.run(DetectionInput(page=repeat, persona="crawler", path=path)).findings
                                    if finding.verification == VerificationStatus.confirmed
                                }
                except TimeoutError:
                    pass
            for finding in findings:
                if finding.fingerprint not in control_candidates:
                    continue
                durable = finding.fingerprint in repeated
                finding.evidence.append(Evidence(
                    kind="dom", summary=(
                        "The same control signal persisted in a second passive observation."
                        if durable else "A second passive observation did not confirm the control signal."
                    ), data={"revalidated": durable},
                ))
                if not durable:
                    finding.verification = VerificationStatus.inconclusive
                    finding.confidence = Confidence.low
        for finding in findings:
            if screenshot is not None:
                finding.evidence.append(Evidence(
                    kind="screenshot", summary="Viewport capture", data={"url": observation.url},
                ))
            observed_timing = (
                finding.category in (BugCategory.stuck_loading, BugCategory.slow_loading)
                and not network.blocked and not network.resource_issues
            )
            if access_blocked or finding.category == BugCategory.network_failure or (
                incomplete and not observed_timing
                and finding.category not in (BugCategory.http_error, BugCategory.broken_link)
            ):
                finding.verification = (
                    VerificationStatus.policy_blocked
                    if adaptive_rendering and (access_blocked or (rendering and rendering.disposition == "policy_restricted"))
                    else VerificationStatus.suspected
                )
                finding.confidence = Confidence.low
        observation.internal_links = [] if access_blocked else links
        journey = None
        if (
            staging_plan is not None and resumed is not None and not incomplete
            and observation.status_code < 400 and document_url(httpx.URL(page.url)) == document_url(target.url)
        ):
            try:
                async with timing.stage("staging_actions", limit=5) if timing else nullcontext():
                    journey = await run_reviewed_journey(page, network, staging_plan, resumed)
            except TimeoutError:
                journey = StagingJourney(stopped_by="The staging observation exceeded its remaining time budget.")
        if staging_plan is not None and journey is None:
            journey = StagingJourney(stopped_by="The reviewed entry did not render at its exact approved URL.")
        accessibility = None
        if check_accessibility:
            try:
                if evidence:
                    async with evidence.stage("accessibility"):
                        accessibility = await audit_accessibility(page)
                else:
                    async with asyncio.timeout(5):
                        accessibility = await audit_accessibility(page)
            except (BrowserError, TimeoutError):
                accessibility = AccessibilityAudit(
                    status="inconclusive", reason="Accessibility evidence exceeded the browser evidence budget.",
                )
        return observation, screenshot, findings, rendering, journey, accessibility, document
