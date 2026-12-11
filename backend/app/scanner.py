"""Render one page in an isolated Chromium session and collect observations."""

import base64
from time import perf_counter

import httpx
from playwright.async_api import Error as BrowserError
from playwright.async_api import Page, Request, Response, ViewportSize, async_playwright

from .models import MAX_URL_LENGTH, FailedRequest, ScanResult
from .network import Network, block_socket
from .policy import Target

MAX_EVENTS = 50
VIEWPORT: ViewportSize = {"width": 1440, "height": 900}

# Let the browser resolve relative URLs, including any <base> element.
LINKS_SCRIPT = """
maxLength => {
    const links = new Set();
    for (const link of document.links) {
        if (links.size === 100) break;
        if (link.origin === location.origin && !link.username && !link.password &&
            ['http:', 'https:'].includes(link.protocol) &&
            link.href.length <= maxLength && link.href !== location.href) {
            links.add(link.href);
        }
    }
    return [...links];
}
"""


async def observe(page: Page, network: Network) -> ScanResult:
    errors: list[str] = []
    failures: list[FailedRequest] = []

    def on_error(error: BrowserError) -> None:
        if len(errors) < MAX_EVENTS:
            errors.append(str(error)[:500])

    def on_failure(request: Request, status: int | None = None) -> None:
        if len(failures) < MAX_EVENTS:
            failures.append(
                FailedRequest(
                    url=request.url[:MAX_URL_LENGTH],
                    method=request.method,
                    status_code=status,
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
    started = perf_counter()
    try:
        response = await page.goto(str(network.target.url), wait_until="load")
    except BrowserError as exc:
        if network.navigation_error:
            raise network.navigation_error from exc
        raise
    elapsed_ms = round((perf_counter() - started) * 1000)
    if response is None:
        raise BrowserError("Navigation returned no HTTP response.")

    title = await page.title()
    links = await page.evaluate(LINKS_SCRIPT, MAX_URL_LENGTH)
    screenshot = await page.screenshot(type="png")
    network.target.check_request(page.url)
    return ScanResult(
        url=page.url,
        title=title[:512],
        status_code=response.status,
        internal_links=links,
        javascript_errors=errors,
        failed_requests=failures,
        load_duration_ms=elapsed_ms,
        screenshot_base64=base64.b64encode(screenshot).decode("ascii"),
    )


async def scan(target: Target) -> ScanResult:
    async with (
        async_playwright() as playwright,
        httpx.AsyncClient(
            trust_env=False, timeout=5, limits=httpx.Limits(max_connections=6)
        ) as client,
    ):
        browser = await playwright.chromium.launch(
            headless=True,
            # Only the explicitly enabled, trusted development fixture can
            # run on machines without Chromium's process sandbox.
            chromium_sandbox=not target.address.is_loopback,
            proxy={"server": "http://offline.invalid:80", "bypass": "<-loopback>"},
            args=[
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--disable-quic",
            ],
        )
        # Each context manager closes its resource, including on cancellation.
        async with browser:
            context = await browser.new_context(
                offline=True,
                service_workers="block",
                accept_downloads=False,
                viewport=VIEWPORT,
            )
            async with context:
                network = Network(target, client)
                context.set_default_timeout(10_000)
                await context.route("**/*", network.handle)
                await context.route_web_socket("**/*", block_socket)
                return await observe(await context.new_page(), network)
