"""Render pages in isolated Chromium contexts for both scans and crawls."""

import asyncio
import base64
import contextvars
import os
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager, nullcontext
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any, Literal, overload

import httpx
from anyio import CancelScope
from playwright.async_api import (
    Browser,
    BrowserContext,
    CDPSession,
    Page,
    Playwright,
    Request,
    Response,
    ViewportSize,
    async_playwright,
)
from playwright.async_api import Error as BrowserError

from .asset_routes import intercept_chromium
from .browser_state import BrowserState
from .egress_proxy import PROXY_LIFETIME_SECONDS, scoped_proxy
from .models import MAX_URL_LENGTH, FailedRequest, PageObservation, ScanResult
from .network import MAX_CONNECTIONS, Budget, DependencyClient, Network
from .policy import Target, origin
from .scan_timing import EvidenceBudget, ScanTiming

MAX_EVENTS = 50
# Full scan: every same-origin link on a page is discovered (bounded only by the
# in-page 1024-link traversal above). No fixed per-page link cap.
MAX_SETTLE_MS = 3_000
HASH_ROUTE = re.compile(r"/(?:[a-zA-Z0-9._~/-]){0,160}")
VIEWPORT: ViewportSize = {"width": 1440, "height": 900}
Device = Literal["desktop", "tablet", "mobile"]
VIEWPORTS: dict[Device, ViewportSize] = {
    "desktop": VIEWPORT, "tablet": {"width": 820, "height": 1180},
    "mobile": {"width": 390, "height": 844},
}

# Let the browser resolve relative URLs, including any <base> element.
LINKS_SCRIPT = r"""
({maxLength, crawl, discoverHashRoutes}) => {
    const links = new Set();
    const nofollow = discoverHashRoutes && [...document.querySelectorAll('meta[name="robots" i]')]
        .slice(0, 32).some(meta => /(?:^|[\s,])(?:nofollow|none)(?:$|[\s,])/i.test(meta.content));
    const limit = Math.min(document.links.length, 1024);
    for (let i = 0; !nofollow && i < limit; i++) {
        const link = document.links[i];
        if (link.origin === location.origin && !link.username && !link.password &&
            (!discoverHashRoutes || (!link.hasAttribute('download') && !link.relList?.contains('nofollow') &&
                !['post', 'put', 'patch', 'delete'].includes(link.getAttribute('data-method')?.toLowerCase()))) &&
            ['http:', 'https:'].includes(link.protocol) &&
            link.href.length <= maxLength) {
            if (crawl) {
                // Fragments do not request another document.
                const base = link.href.split('#')[0];
                const route = discoverHashRoutes && /^#!?\/[a-zA-Z0-9._~/-]{0,160}$/.test(link.hash);
                const url = route ? link.href : base;
                if (url === location.href ||
                    (!route && base === location.href.split('#')[0] && link.href.includes('#'))) continue;
                links.add(url);
            } else if (link.href !== location.href) {
                links.add(link.href);
            }
        }
    }
    return { title: document.title.slice(0, 512), urls: [...links], nofollow, truncated: document.links.length > limit };
}
"""


def _cgroup_memory_limit_bytes() -> int | None:
    """Read the cgroup memory limit (v2 ``memory.max`` or v1 ``limit_in_bytes``).

    Returns null when unreadable or when no meaningful limit is set (e.g. the
    host cgroup with an effectively unlimited ceiling).
    """
    for candidate in (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        try:
            raw = candidate.read_text().strip().split()[0]
            value = int(raw)
        except (OSError, ValueError, IndexError):
            continue
        # ~9e15 bytes is the kernel's "unlimited" sentinel for cgroup v2.
        if value > 0 and value < 8_000_000_000_000:
            return value
    return None


def _default_max_browsers() -> int:
    """Choose a memory-aware Chromium process cap.

    Container memory is the binding constraint on most hosts: an idle Chromium
    renderer costs roughly 40-80 MiB, so eight processes can easily exceed a
    512 MiB container. Cap at four by default and scale down when the cgroup
    limit is tight.
    """
    cpu_cap = max(1, min((os.cpu_count() or 2), 4))
    limit = _cgroup_memory_limit_bytes()
    if limit is not None:
        # Reserve headroom for the scanner process, Python, and the OS.
        if limit < 300 * 1024 * 1024:
            return 1
        if limit < 600 * 1024 * 1024:
            return min(cpu_cap, 2)
    return cpu_cap


def _default_idle_ttl_seconds() -> int:
    return int(os.getenv("MIRROR_BROWSER_IDLE_TTL", "300"))


@overload
async def observe(
    page: Page, network: Network, *, crawl: Literal[True], settle_ms: int = 0,
    after_commit: Callable[[], Awaitable[None]] | None = None,
    discover_hash_routes: bool = False, timing: ScanTiming | None = None,
    evidence_limits: list[str] | None = None, evidence_budget: EvidenceBudget | None = None,
    status_holder: list[int] | None = None, document_commit_limit: float = 4,
) -> PageObservation: ...


@overload
async def observe(
    page: Page, network: Network, *, crawl: Literal[False] = False,
    status_holder: list[int] | None = None, document_commit_limit: float = 4,
) -> ScanResult: ...


async def observe(
    page: Page, network: Network, *, crawl: bool = False, settle_ms: int = 0,
    after_commit: Callable[[], Awaitable[None]] | None = None,
    discover_hash_routes: bool = False, timing: ScanTiming | None = None,
    evidence_limits: list[str] | None = None, evidence_budget: EvidenceBudget | None = None,
    status_holder: list[int] | None = None, document_commit_limit: float = 4,
) -> PageObservation:
    errors: list[str] = []
    failures: list[FailedRequest] = []

    def on_error(error: BrowserError) -> None:
        if len(errors) < MAX_EVENTS:
            errors.append(str(error)[:500])

    def on_failure(request: Request, status: int | None = None) -> None:
        if len(failures) < MAX_EVENTS:
            failures.append(
                FailedRequest(
                    url=(origin(httpx.URL(request.url)) if request.redirected_from
                         else request.url[:MAX_URL_LENGTH]),
                    method=request.method,
                    status_code=status,
                    policy_blocked=status is None and request.url in network.denied_urls,
                    error=f"HTTP {status}"
                    if status
                    else request.failure or "Request failed",
                )
            )

    def on_response(response: Response) -> None:
        # HTTP errors are completed responses, so "requestfailed" misses them.
        if response.status >= 400:
            on_failure(response.request, response.status)

    page.on("pageerror", on_error)
    page.on("requestfailed", on_failure)
    page.on("response", on_response)
    route = network.target.url.fragment if discover_hash_routes else ""
    route = route if HASH_ROUTE.fullmatch(route.removeprefix("!")) else ""
    navigation = str(httpx.URL(network.document_url).copy_with(fragment=route or None)) if route else network.document_url
    started = perf_counter()
    try:
        async with timing.stage("document_commit", limit=document_commit_limit) if timing else nullcontext():
            response = await page.goto(
                navigation, wait_until="commit" if after_commit else "load",
            )
        if status_holder is not None and response is not None:
            status_holder[0] = response.status
    except BrowserError as exc:
        if network.navigation_error:
            raise network.navigation_error from exc
        raise
    elapsed_ms = round((perf_counter() - started) * 1000)
    if response is None:
        raise BrowserError("Navigation returned no HTTP response.")

    if after_commit:
        await after_commit()
    elif settle_ms:
        # Only the passive inspection path requests a short, fixed observation
        # window for delayed hydration. All network gates remain in force.
        await asyncio.sleep(min(MAX_SETTLE_MS, settle_ms) / 1000)
    title = ""
    discovery: dict[str, Any] = {"urls": [], "nofollow": False, "truncated": False}
    try:
        async with evidence_budget.stage("page_metadata") if evidence_budget else nullcontext():
            discovery = await page.evaluate(
                LINKS_SCRIPT,
                {"maxLength": MAX_URL_LENGTH, "crawl": crawl, "discoverHashRoutes": discover_hash_routes},
            )
            title = discovery["title"]
    except (TimeoutError, BrowserError):
        if evidence_limits is None:
            raise
        discovery["truncated"] = True
        evidence_limits.append("Title and route discovery did not finish within the browser evidence budget.")
    nofollow = discover_hash_routes and (
        discovery["nofollow"] or bool(re.search(
            r"(?:^|[\s,])(?:nofollow|none)(?=$|[\s,])", response.headers.get("x-robots-tag", ""), re.I,
        ))
    )
    # Keep the single-page event listeners collecting through screenshot capture.
    screenshot = None if crawl else await capture_viewport(page, jpeg=False, max_bytes=2 * 1024 * 1024, compact=False)
    network.target.check_request(page.url)
    report = PageObservation(
        # A script can update location through the History API. Keep the
        # original document URL as the key that joins a crawl to its graph.
        url=navigation if crawl else page.url,
        title=title[:512],
        status_code=response.status,
        internal_links=[] if nofollow else discovery["urls"],
        route_discovery_limited=discovery["truncated"] or nofollow, links_nofollow=nofollow,
        javascript_errors=errors,
        failed_requests=failures,
        load_duration_ms=elapsed_ms,
    )
    # Pydantic copies input lists. Keep recording late browser events in the
    # returned observation while a persona interacts with this page.
    errors = report.javascript_errors
    failures = report.failed_requests
    if screenshot is None:
        return report
    # Free the raw frame before base64 encoding so the large buffer is not
    # retained alongside the encoded evidence for the duration of serialization.
    encoded = base64.b64encode(screenshot).decode("ascii")
    del screenshot
    return ScanResult(
        **report.model_dump(),
        screenshot_base64=encoded,
    )


async def start_playwright(timing: ScanTiming | None) -> Playwright:
    startup = asyncio.create_task(async_playwright().start())
    try:
        async with timing.stage("playwright_start", limit=4) if timing else nullcontext():
            return await asyncio.shield(startup)
    except (asyncio.CancelledError, TimeoutError):
        with CancelScope(shield=True):
            driver = await startup
            await driver.stop()
        raise


async def launch_browser(
    playwright: Playwright, target: Target, timing: ScanTiming | None,
) -> Browser:
    async with timing.stage("browser_launch", limit=4) if timing else nullcontext():
        return await playwright.chromium.launch(
            headless=True,
            # Only the explicitly enabled, trusted development fixture can
            # run on machines without Chromium's process sandbox.
            chromium_sandbox=os.getenv("MIRROR_CLOUD") == "1" or not target.address.is_loopback,
            # Do not inherit service credentials into the browser process.
            env={key: os.environ[key] for key in ("HOME", "PATH", "LANG", "TMPDIR") if key in os.environ},
            proxy={"server": "http://offline.invalid:80", "bypass": "<-loopback>"},
            args=[
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--disable-quic",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
            ],
        )


_current_session_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_session_id", default=None
)


def _next_session_id() -> str:
    return uuid.uuid4().hex


class BrowserPool:
    """Reuse Chromium processes while keeping browser contexts isolated.

    Contexts are created per page/session and closed when that session ends.
    The browser process itself stays alive across sessions for reuse, so
    ``browser_close`` under pool mode means "release session contexts back to
    the pool" rather than "shut down Chromium".

    Multiple Chromium processes are kept per sandbox mode so concurrent scans
    can render in parallel instead of serializing through a single browser.
    Browser capacity is derived from container memory and CPU count, not
    blindly from ``cpu_count`` alone.

    A single browser process may serve several concurrent scans; each scan
    owns its own browser context (cookies, storage, cache are isolated) and
    releases its lease exactly once on teardown.
    """

    # One Chromium process can safely host several isolated contexts. Keep the
    # cap modest so memory stays bounded under concurrency.
    MAX_LEASES_PER_BROWSER = 4

    def __init__(
        self,
        *,
        max_browsers: int | None = None,
        idle_ttl_seconds: int | None = None,
    ) -> None:
        self._playwright: Playwright | None = None
        self._browsers: dict[bool, list[Browser]] = {}
        # browser → session_id → set of contexts owned by that session.
        self._contexts: dict[Browser, dict[str, set[BrowserContext]]] = {}
        # Active leases per browser. A browser process may be shared by
        # concurrent scans; each scan owns its own contexts and releases its
        # lease exactly once on teardown.
        self._leases: dict[Browser, int] = {}
        # Last time each browser was released back to the pool, for idle TTL.
        self._last_released: dict[Browser, float] = {}
        self._lock = asyncio.Lock()
        self._closed = False
        self._max_browsers = max_browsers if max_browsers is not None else _default_max_browsers()
        self._idle_ttl_seconds = idle_ttl_seconds if idle_ttl_seconds is not None else _default_idle_ttl_seconds()

    async def _evict_idle_and_unhealthy(self, sandbox: bool) -> None:
        """Close idle browsers past their TTL and disconnected browsers.

        Never evict a browser that still has active leases — concurrent scans
        may be sharing it.
        """
        now = monotonic()
        browsers = self._browsers.setdefault(sandbox, [])
        survivors: list[Browser] = []
        for browser in browsers:
            try:
                connected = browser.is_connected()
            except Exception:
                connected = False
            if not connected:
                try:
                    await browser.close()
                except Exception:
                    pass
                self._contexts.pop(browser, None)
                self._leases.pop(browser, None)
                self._last_released.pop(browser, None)
                continue
            # Never evict a browser with active leases.
            if self._leases.get(browser, 0) > 0:
                survivors.append(browser)
                continue
            last = self._last_released.get(browser)
            if last is not None and (now - last) >= self._idle_ttl_seconds:
                try:
                    await browser.close()
                except Exception:
                    pass
                self._contexts.pop(browser, None)
                self._leases.pop(browser, None)
                self._last_released.pop(browser, None)
                continue
            survivors.append(browser)
        self._browsers[sandbox] = survivors

    async def get(self, target: Target, timing: ScanTiming | None) -> Browser:
        sandbox = os.getenv("MIRROR_CLOUD") == "1" or not target.address.is_loopback
        async with self._lock:
            if self._closed:
                raise RuntimeError("The browser pool is closed.")
            browsers = self._browsers.setdefault(sandbox, [])
            # Evict idle/unhealthy browsers before selecting.
            await self._evict_idle_and_unhealthy(sandbox)
            browsers = self._browsers[sandbox]
            # Prefer a connected browser with available lease capacity. Contexts
            # are isolated per scan even when they share a Chromium process.
            for browser in browsers:
                if (
                    browser.is_connected()
                    and self._leases.get(browser, 0) < self.MAX_LEASES_PER_BROWSER
                ):
                    self._leases[browser] = self._leases.get(browser, 0) + 1
                    self._last_released.pop(browser, None)
                    return browser
            # Create a new browser if under the concurrency limit.
            if len(browsers) < self._max_browsers:
                if self._playwright is None:
                    self._playwright = await start_playwright(timing)
                browser = await launch_browser(self._playwright, target, timing)
                browsers.append(browser)
                self._contexts.setdefault(browser, {})
                self._leases[browser] = 1
                return browser
            # Otherwise return the least-loaded connected browser.
            available = [b for b in browsers if b.is_connected()]
            if available:
                chosen = min(
                    available,
                    key=lambda b: (self._leases.get(b, 0), sum(len(s) for s in self._contexts.get(b, {}).values())),
                )
                self._leases[chosen] = self._leases.get(chosen, 0) + 1
                return chosen
            # All browsers leased; reuse the least-loaded one.
            connected = [b for b in browsers if b.is_connected()]
            if connected:
                chosen = min(
                    connected,
                    key=lambda b: (self._leases.get(b, 0), sum(len(s) for s in self._contexts.get(b, {}).values())),
                )
                self._leases[chosen] = self._leases.get(chosen, 0) + 1
                return chosen
            # All browsers disconnected; launch a replacement.
            if self._playwright is None:
                self._playwright = await start_playwright(timing)
            browser = await launch_browser(self._playwright, target, timing)
            browsers.append(browser)
            self._contexts.setdefault(browser, {})
            self._leases[browser] = 1
            return browser

    async def release(self, browser: Browser) -> None:
        async with self._lock:
            count = self._leases.get(browser, 0)
            if count > 1:
                self._leases[browser] = count - 1
            else:
                self._leases.pop(browser, None)
            self._last_released[browser] = monotonic()

    async def track_context(
        self, browser: Browser, context: BrowserContext, session_id: str | None = None
    ) -> None:
        sid = session_id or _current_session_id.get()
        if sid is None:
            return
        async with self._lock:
            self._contexts.setdefault(browser, {}).setdefault(sid, set()).add(context)

    async def untrack_context(
        self, browser: Browser, context: BrowserContext, session_id: str | None = None
    ) -> None:
        sid = session_id or _current_session_id.get()
        async with self._lock:
            sessions = self._contexts.get(browser)
            if sessions is None:
                return
            if sid is not None:
                contexts = sessions.get(sid)
                if contexts is not None:
                    contexts.discard(context)
                    if not contexts:
                        sessions.pop(sid, None)
            if not sessions:
                self._contexts.pop(browser, None)

    async def close_session_contexts(self, browser: Browser, session_id: str | None = None) -> int:
        """Close only this session's contexts for this browser.

        Returns the number of contexts actually closed. Normal session contexts
        are already closed by ``page_resources``; this only catches stragglers
        from cancelled or failed scans. Other concurrent scans sharing the same
        browser are unaffected.
        """
        sid = session_id or _current_session_id.get()
        async with self._lock:
            sessions = self._contexts.get(browser)
            if sessions is None:
                return 0
            if sid is not None:
                contexts = set(sessions.get(sid, ()))
            else:
                # Pool shutdown: close every context for this browser.
                contexts = set()
                for session_contexts in sessions.values():
                    contexts.update(session_contexts)
        closed = 0
        for context in contexts:
            try:
                if not context.is_closed():
                    await context.close()
                    closed += 1
            except Exception:
                pass
        if sid is not None:
            async with self._lock:
                sessions = self._contexts.get(browser)
                if sessions is not None:
                    sessions.pop(sid, None)
                    if not sessions:
                        self._contexts.pop(browser, None)
        return closed

    async def close_all_contexts(self, browser: Browser) -> int:
        """Close every context for this browser (used at pool shutdown)."""
        return await self.close_session_contexts(browser, session_id=None)

    async def close(self) -> None:
        async with self._lock:
            self._closed = True
            all_browsers = [b for group in self._browsers.values() for b in group]
            self._browsers = {}
            playwright, self._playwright = self._playwright, None
        async with AsyncExitStack() as stack:
            if playwright is not None:
                stack.push_async_callback(playwright.stop)
            for browser in all_browsers:
                await self.close_all_contexts(browser)
                stack.push_async_callback(browser.close)


_browser_pool: BrowserPool | None = None


@asynccontextmanager
async def browser_pool_lifecycle(
    *,
    max_browsers: int | None = None,
    idle_ttl_seconds: int | None = None,
) -> AsyncIterator[None]:
    """Enable shared browser processes for the application lifespan."""
    global _browser_pool
    if _browser_pool is not None:
        raise RuntimeError("A browser pool is already active.")
    pool = BrowserPool(max_browsers=max_browsers, idle_ttl_seconds=idle_ttl_seconds)
    _browser_pool = pool
    try:
        yield
    finally:
        _browser_pool = None
        with CancelScope(shield=True):
            await pool.close()


@asynccontextmanager
async def browser_session(target: Target, *, timing: ScanTiming | None = None) -> AsyncIterator[Browser]:
    session_id = _next_session_id()
    token = _current_session_id.set(session_id)
    try:
        if _browser_pool is not None:
            browser = None
            try:
                browser = await _browser_pool.get(target, timing)
                yield browser
            finally:
                if browser is not None:
                    # Session teardown under pooled Chromium: close only this
                    # session's contexts (never a concurrent scan's contexts
                    # sharing the same browser), then release the lease back to
                    # the pool. This runs even on cancellation so leases cannot
                    # leak. The Chromium process itself stays alive for reuse;
                    # only session contexts are closed here — distinct from
                    # physical browser shutdown in the non-pool path below.
                    if timing is not None:
                        async with timing.stage("browser_close"):
                            await _browser_pool.close_session_contexts(browser, session_id=session_id)
                            await _browser_pool.release(browser)
                    else:
                        await _browser_pool.close_session_contexts(browser, session_id=session_id)
                        await _browser_pool.release(browser)
            return

        # Cancellation during driver bootstrap used to abandon the
        # initialization task before __aenter__ could register cleanup. Finish
        # the hand-off first.
        playwright = await start_playwright(timing)
        try:
            browser = await launch_browser(playwright, target, timing)
            # Each context manager closes its resource, including on
            # cancellation.
            try:
                yield browser
            finally:
                with CancelScope(shield=True):
                    async with timing.stage("browser_close") if timing else nullcontext():
                        await browser.close()
        finally:
            with CancelScope(shield=True):
                async with timing.stage("playwright_stop") if timing else nullcontext():
                    await playwright.stop()
    finally:
        _current_session_id.reset(token)


async def strip_cookie(request: httpx.Request) -> None:
    # httpx maintains its own cookie jar even when Chromium gets no Set-Cookie.
    if request.extensions.get("mirror_session_cookie") is not True:
        request.headers.pop("cookie", None)


def target_client(target: Target, proxy_url: str | None) -> DependencyClient:
    use_proxy = bool(proxy_url and not target.address.is_loopback)

    def connect() -> httpx.AsyncClient:
        proxy = scoped_proxy(proxy_url, origin(target.url), str(target.address)) if proxy_url and use_proxy else None
        return httpx.AsyncClient(
            trust_env=False,
            timeout=5,
            limits=httpx.Limits(
                max_connections=MAX_CONNECTIONS,
                max_keepalive_connections=MAX_CONNECTIONS,
                keepalive_expiry=2.0,
            ),
            proxy=proxy,
            event_hooks={"request": [strip_cookie]},
        )

    return DependencyClient(
        target, connect(), use_proxy, renew=connect if use_proxy else None,
        renew_after=monotonic() + PROXY_LIFETIME_SECONDS - 6,
    )


@asynccontextmanager
async def page_resources(timing: ScanTiming | None) -> AsyncIterator[AsyncExitStack]:
    stack = AsyncExitStack()
    try:
        yield stack
    finally:
        with CancelScope(shield=True):
            async with timing.stage("page_cleanup") if timing else nullcontext():
                await stack.aclose()


@asynccontextmanager
async def pooled_context(
    browser: Browser, context: BrowserContext, session_id: str | None = None
) -> AsyncIterator[BrowserContext]:
    """Track a browser context with the lifespan pool for leak detection.

    The context is registered when created and untracked once it is safely
    owned by the page stack (which closes it on teardown). Stragglers from
    cancelled or failed scans are closed by ``BrowserPool.close_session_contexts``.

    ``session_id`` is captured explicitly rather than read from ContextVar so
    that child tasks spawned with ``asyncio.create_task`` cannot accidentally
    inherit the wrong session ownership.
    """
    sid = session_id or _current_session_id.get()
    if _browser_pool is not None and sid is not None:
        await _browser_pool.track_context(browser, context, sid)
    try:
        yield context
    finally:
        if _browser_pool is not None and sid is not None:
            await _browser_pool.untrack_context(browser, context, sid)


@asynccontextmanager
async def open_page(
    browser: Browser, target: Target, budget: Budget, *, mobile: bool = False,
    dependencies: tuple[Target, ...] = (), observe_dependencies: bool = False,
    device: Device | None = None, timing: ScanTiming | None = None,
    browser_state: BrowserState | None = None, document_timeout: float = 5.0,
) -> AsyncIterator[tuple[Page, Network]]:
    """Isolate cookies, storage and route handlers on every visit."""
    # Capture the session id explicitly so child tasks cannot inherit the
    # wrong ContextVar value for context ownership tracking.
    session_id = _current_session_id.get()
    device = device or ("mobile" if mobile else "desktop")
    proxy_url = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip() or None
    async with page_resources(timing) as stack:
        primary = target_client(target, proxy_url)
        await stack.enter_async_context(primary.client)
        approved = {}
        for dependency in dependencies:
            scoped = target_client(dependency, proxy_url)
            await stack.enter_async_context(scoped.client)
            approved[origin(dependency.url)] = scoped
        async with timing.stage("browser_context", limit=5) if timing else nullcontext():
            context = await browser.new_context(
                offline=True,
                service_workers="block",
                accept_downloads=False,
                viewport=VIEWPORTS[device],
                is_mobile=device != "desktop",
                has_touch=device != "desktop",
            )
            async with pooled_context(browser, context, session_id=session_id) as ctx:
                await stack.enter_async_context(ctx)
                network = Network(
                    target, primary.client, budget, via_proxy=primary.via_proxy, dependencies=approved,
                    observe_dependencies=observe_dependencies, primary_scope=primary,
                    browser_state=browser_state, document_timeout=document_timeout,
                )
                stack.push_async_callback(network.close)
                navigation_timeout = max(10_000, int(document_timeout * 1000))
                ctx.set_default_timeout(navigation_timeout)
                ctx.set_default_navigation_timeout(navigation_timeout)
                ctx.set_default_timeout(10_000)
                await ctx.route_web_socket("**/*", network.block_websocket)
                if approved:
                    page = await ctx.new_page()
                    await intercept_chromium(await ctx.new_cdp_session(page), network.handle)
                else:
                    await ctx.route("**/*", network.handle)
                    page = await ctx.new_page()
        yield page, network


async def capture_compositor_frame(session: CDPSession, viewport: ViewportSize) -> str | None:
    """Read one live frame from a busy compositor without forcing a repaint."""
    frame: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    def accept(event: dict[str, Any]) -> None:
        if not frame.done() and (data := event.get("data")) and isinstance(data, str):
            frame.set_result(data)

    session.on("Page.screencastFrame", accept)
    try:
        async with asyncio.timeout(0.5):
            await session.send("Page.startScreencast", {
                "format": "jpeg", "quality": 72, "everyNthFrame": 1,
                "maxWidth": round(viewport["width"] * 0.625),
                "maxHeight": round(viewport["height"] * 0.625),
            })
            return await frame
    except (TimeoutError, BrowserError):
        return None
    finally:
        session.remove_listener("Page.screencastFrame", accept)
        try:
            async with asyncio.timeout(0.25):
                await session.send("Page.stopScreencast")
        except (TimeoutError, BrowserError):
            pass


async def capture_viewport(page: Page, *, jpeg: bool, max_bytes: int, compact: bool = False) -> bytes | None:
    """Capture the Chromium compositor viewport without waiting on document fonts."""
    session = await page.context.new_cdp_session(page)
    try:
        options: dict[str, object] = {
            "format": "jpeg" if jpeg or compact else "png", "fromSurface": True,
            "captureBeyondViewport": False, "optimizeForSpeed": True,
        }
        if jpeg or compact:
            options["quality"] = 72 if compact else 58
        encoded = None
        if compact and (viewport := page.viewport_size):
            encoded = await capture_compositor_frame(session, viewport)
            options["clip"] = {"x": 0, "y": 0, **viewport, "scale": 0.625}
        if encoded is None:
            encoded = (await session.send("Page.captureScreenshot", options))["data"]
        if len(encoded) > ((max_bytes + 2) // 3) * 4:
            return None
        data = base64.b64decode(encoded, validate=True)
        return data if len(data) <= max_bytes else None
    finally:
        # The context owns the session if cancellation already closed it.
        try:
            async with asyncio.timeout(0.25):
                await session.detach()
        except (TimeoutError, BrowserError):
            pass


async def scan(target: Target) -> ScanResult:
    async with (
        browser_session(target) as browser,
        open_page(browser, target, Budget()) as (page, network),
    ):
        return await observe(page, network)
