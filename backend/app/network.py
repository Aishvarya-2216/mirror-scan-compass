"""The only path from a browser request to the approved HTTP server."""

import httpx
from playwright.async_api import Route, WebSocketRoute

from .policy import Blocked, Target

MAX_REQUESTS = 40
MAX_RESOURCE_BYTES = 2 * 1024 * 1024
MAX_SCAN_BYTES = 8 * 1024 * 1024

# Do not relay cookies, redirect instructions, connection hints or reporting URLs.
RESPONSE_HEADERS = {
    "content-type",
    "content-security-policy",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
}


class Network:
    def __init__(self, target: Target, client: httpx.AsyncClient):
        self.target = target
        self.client = client
        self.requests = 0
        self.bytes_read = 0
        self.navigation_error: Exception | None = None

    async def fetch(
        self, method: str, raw_url: str
    ) -> tuple[int, dict[str, str], bytes]:
        self.requests += 1
        if self.requests > MAX_REQUESTS or self.bytes_read >= MAX_SCAN_BYTES:
            raise Blocked("Scan request or byte limit reached.")
        if method not in {"GET", "HEAD"}:
            raise Blocked("Only GET and HEAD are allowed.")
        url = self.target.check_request(raw_url)

        # Connect to the pinned IP, retaining the real host for HTTP and TLS
        # certificate verification. Never forward arbitrary browser headers.
        async with self.client.stream(
            method,
            url.copy_with(host=str(self.target.address)),
            headers={"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"},
            extensions={"sni_hostname": url.raw_host.decode("ascii")},
            follow_redirects=False,
        ) as response:
            # Passing a redirect to Chromium could bypass Playwright routing.
            if 300 <= response.status_code < 400:
                raise Blocked("HTTP redirects are disabled. Use the final URL.")
            if (
                response.headers.get("content-encoding", "identity").lower()
                != "identity"
            ):
                raise Blocked("Compressed responses are disabled.")
            headers = {
                key: value
                for key, value in response.headers.items()
                if key in RESPONSE_HEADERS
            }
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=65536):
                self.bytes_read += len(chunk)
                if (
                    self.bytes_read > MAX_SCAN_BYTES
                    or len(body) + len(chunk) > MAX_RESOURCE_BYTES
                ):
                    raise Blocked("Response exceeds the byte limit.")
                body.extend(chunk)
            return response.status_code, headers, bytes(body)

    async def handle(self, route: Route) -> None:
        request = route.request
        initial = self.requests == 0 and request.resource_type == "document"
        try:
            if request.resource_type == "document" and not initial:
                raise Blocked("Extra navigations and frames are disabled.")
            status, headers, body = await self.fetch(request.method, request.url)
        except (Blocked, httpx.HTTPError, httpx.InvalidURL) as exc:
            if initial:
                self.navigation_error = exc
            await route.abort(
                "blockedbyclient" if isinstance(exc, Blocked) else "failed"
            )
            return
        await route.fulfill(status=status, headers=headers, body=body)


async def block_socket(socket: WebSocketRoute) -> None:
    # Never call connect_to_server(), even for the approved origin.
    await socket.close(code=1008, reason="WebSockets are disabled")
