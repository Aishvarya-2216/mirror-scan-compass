"""Bounded breadth-first traversal of one approved origin."""

import base64
from collections import deque
from collections.abc import Callable, Iterator

import httpx
from playwright.async_api import Error as BrowserError

from .detection.engine import default_engine
from .detection.models import DetectionInput
from .detection.signals import apply_rendering_signals, capture_signals
from .models import (
    CrawlResult,
    Edge,
    Finding,
    FindingKind,
    Limit,
    NavigationGraph,
    Node,
    PageObservation,
)
from .network import Budget, BudgetExceeded
from .policy import Blocked, Target
from .readiness import Rendering, observe_rendering
from .scanner import browser_session, observe, open_page


def document_url(url: httpx.URL) -> str:
    # Give the bare origin a slash and drop fragments. Keep the encoded path
    # and query intact because different queries can represent different pages.
    return str(url.copy_with(raw_path=url.raw_path, fragment=None))


def internal_links(target: Target, links: list[str]) -> list[str]:
    """Recheck browser output on the server before adding anything to the queue."""
    unique: dict[str, None] = {}
    for link in links:
        try:
            url = target.check_request(link)
        except Blocked:
            continue
        unique[document_url(url)] = None
    return list(unique)


def page_findings(page: PageObservation, path: list[str]) -> Iterator[Finding]:
    status = page.status_code
    if status >= 400:
        yield Finding(
            kind="broken_link"
            if len(path) > 1 and status in (404, 410)
            else "http_error",
            url=path[-1],
            status_code=status,
            message=f"HTTP {status}",
            path=path,
        )
    for message in page.javascript_errors:
        yield Finding(kind="javascript_error", url=path[-1], message=message, path=path)
    for failure in page.failed_requests:
        # Playwright also emits a response event for the document itself.
        if failure.url == path[-1] and failure.status_code == status:
            continue
        kind: FindingKind
        if failure.status_code is not None:
            kind = "http_error"
        elif failure.policy_blocked or "ERR_BLOCKED_BY_CLIENT" in failure.error:
            kind = "blocked_request"
        else:
            kind = "network_error"
        yield Finding(
            kind=kind,
            url=failure.url,
            status_code=failure.status_code,
            message=f"{failure.method} {failure.error}",
            path=path,
        )


async def crawl(
    target: Target,
    *,
    max_depth: int,
    max_pages: int,
    mobile: bool = False,
    probe_focus: bool = False,
    render_wait_ms: int = 0,
    minimum_observation_ms: int = 0,
    on_start_screenshot: Callable[[str], None] | None = None,
) -> CrawlResult:
    start = document_url(target.url)
    queue = deque([[start]])
    visited = {start}
    nodes = {start: Node(url=start, depth=0)}
    edges: list[Edge] = []
    pages: list[PageObservation] = []
    findings: list[Finding] = []
    limits: set[Limit] = set()
    budget = Budget()
    detection_inputs: list[DetectionInput] = []

    async with browser_session(target) as browser:
        while queue:
            path = queue.popleft()
            node = nodes[path[-1]]
            try:
                budget.check_available()
                # Reuse the seed's pinned address. Never resolve a child URL.
                child = Target(target.check_request(node.url), target.address)
                async with open_page(browser, child, budget, mobile=mobile) as (
                    page,
                    network,
                ):
                    rendering: Rendering | None = None

                    async def settle() -> None:
                        nonlocal rendering
                        rendering = await observe_rendering(page, network, render_wait_ms, minimum_ms=minimum_observation_ms)

                    report = await observe(
                        page, network, crawl=True,
                        after_commit=settle if render_wait_ms else None,
                    )
                    if rendering is not None and rendering.load_event_ms is not None:
                        report.load_duration_ms = rendering.load_event_ms
                    if node.depth == 0 and on_start_screenshot:
                        png = await page.screenshot(type="png")
                        child.check_request(page.url)
                        on_start_screenshot(base64.b64encode(png).decode("ascii"))
                    # Phase 4: snapshot detector signals while the page is alive.
                    signals = await capture_signals(
                        page,
                        report,
                        device="mobile" if mobile else "desktop",
                        probe_focus=probe_focus and child.address.is_loopback,
                    )
                    apply_rendering_signals(signals, rendering)
            except BudgetExceeded:
                node.state = "limited"
                break
            except (
                Blocked,
                httpx.HTTPError,
                httpx.InvalidURL,
                BrowserError,
                OSError,
            ) as exc:
                if node.depth == 0 or not browser.is_connected():
                    raise
                blocked = isinstance(exc, Blocked)
                node.state = "blocked" if blocked else "failed"
                findings.append(
                    Finding(
                        kind="blocked_request" if blocked else "network_error",
                        url=node.url,
                        message=str(exc)
                        if blocked
                        else "Could not load the linked page.",
                        path=path,
                    )
                )
                continue

            node.state = "scanned"
            node.status_code = report.status_code
            report.internal_links = internal_links(target, report.internal_links)
            pages.append(report)
            findings.extend(page_findings(report, path))
            detection_inputs.append(
                DetectionInput(page=signals, persona="crawler", path=list(path))
            )

            for link in report.internal_links:
                # Keep every edge, even if its destination was visited earlier.
                edges.append(Edge(source=node.url, target=link))
                if link in visited:
                    continue
                nodes.setdefault(link, Node(url=link, depth=node.depth + 1))
                if node.depth >= max_depth:
                    limits.add("max_depth")
                elif len(visited) >= max_pages:
                    limits.add("max_pages")
                else:
                    # Mark on enqueue so two parents cannot schedule the same page.
                    visited.add(link)
                    queue.append([*path, link])

    if budget.stopped_by:
        limits.add(budget.stopped_by)

    # BFS discovers the shortest path first. Keep it when several pages report
    # the same resource failure or a script throws the same exception twice.
    unique: dict[tuple[str, str, int | None, str], Finding] = {}
    for finding in findings:
        key = (finding.kind, finding.url, finding.status_code, finding.message)
        unique.setdefault(key, finding)

    return CrawlResult(
        start_url=start,
        graph=NavigationGraph(nodes=list(nodes.values()), edges=edges),
        pages=pages,
        findings=list(unique.values()),
        limits_reached=sorted(limits),
        requests_used=budget.requests,
        response_bytes=budget.bytes_read,
        bugs=default_engine().run_all(detection_inputs).findings,
    )
