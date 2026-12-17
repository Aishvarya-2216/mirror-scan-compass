"""The only path from a browser request to the approved HTTP server."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

import httpx
from playwright.async_api import Route, WebSocketRoute

from .policy import Blocked, Target

MAX_REQUESTS = 40
MAX_RESOURCE_BYTES = 2 * 1024 * 1024
MAX_SCAN_BYTES = 8 * 1024 * 1024
MAX_DOCUMENT_REDIRECTS = 3
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
FetchResult = tuple[int, dict[str, str], bytes]

# Do not relay cookies, redirect instructions, connection hints or reporting URLs.
RESPONSE_HEADERS = {
    "content-type",
    "content-security-policy",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
}


class BudgetExceeded(Blocked):
    """Stop exploration without labelling a skipped page as broken."""


class DocumentRedirect(Exception):
    def __init__(self, location: str):
        self.location = location


@dataclass
class Budget:
    """One per API call. Updates never yield between checking and charging."""

    requests: int = 0
    bytes_read: int = 0
    stopped_by: Literal["requests", "bytes"] | None = None

    def check_available(self) -> None:
        if self.bytes_read >= MAX_SCAN_BYTES:
            self.stopped_by = "bytes"
        elif self.requests >= MAX_REQUESTS and not self.stopped_by:
            self.stopped_by = "requests"
        if self.stopped_by:
            raise BudgetExceeded("Scan request or byte limit reached.")

    def check_size(self, size: int) -> None:
        if self.stopped_by == "bytes" or self.bytes_read + size > MAX_SCAN_BYTES:
            self.stopped_by = "bytes"
            raise BudgetExceeded("Response exceeds the scan byte limit.")

    def charge_bytes(self, size: int) -> None:
        self.check_size(size)
        self.bytes_read += size


class Network:
    def __init__(
        self,
        target: Target,
        client: httpx.AsyncClient,
        budget: Budget | None = None,
        *,
        via_proxy: bool = False,
    ):
        self.target = target
        self.client = client
        self.budget = budget if budget is not None else Budget()
        # The proxy receives a signed grant for this exact origin and pin.
        self.via_proxy = via_proxy
        self.document_url = str(target.url)
        self.initial_response: FetchResult | None = None
        self.document_started = False
        self.navigation_error: Exception | None = None
        self.document_digest: bytes | None = None
        self.latency_ms = 0
        self.allowed_after_load: frozenset[str] | None = None
        self.blocked: list[str] = []

    async def block_websocket(self, socket: WebSocketRoute) -> None:
        self.record_block("WebSocket", socket.url)
        await block_socket(socket)

    def record_block(self, reason: str, url: str) -> None:
        if len(self.blocked) < MAX_REQUESTS:
            # Never echo query strings or credentials from blocked destinations.
            try:
                parsed = httpx.URL(url)
                resource = f"{parsed.scheme}://{parsed.host}{parsed.path}"[:256]
            except (httpx.InvalidURL, ValueError):
                resource = "invalid resource"
            self.blocked.append(f"{reason} · {resource}")

    async def fetch(
        self, method: str, raw_url: str, *, preflight: bool = False
    ) -> FetchResult:
        self.budget.check_available()
        self.budget.requests += 1
        if method not in {"GET", "HEAD"}:
            raise Blocked("Only GET and HEAD are allowed.")
        url = self.target.check_request(raw_url)
        if (
            self.allowed_after_load is not None
            and str(url) not in self.allowed_after_load
        ):
            raise Blocked("Request outside the permitted interaction.")

        # Connect to the pinned IP, retaining the real host for HTTP and TLS
        # certificate verification. Never forward arbitrary browser headers.
        # Via the proxy, retain the host for TLS and use the signed address pin.
        if self.via_proxy:
            request_url = url
            extensions: dict[str, object] | None = None
        else:
            request_url = url.copy_with(host=str(self.target.address))
            extensions = {"sni_hostname": url.raw_host.decode("ascii")}
        async with self.client.stream(
            method,
            request_url,
            headers={"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"},
            extensions=extensions,
            follow_redirects=False,
        ) as response:
            # Passing a redirect to Chromium could bypass Playwright routing.
            if 300 <= response.status_code < 400:
                if preflight and response.status_code in REDIRECT_STATUSES and (location := response.headers.get("location")):
                    raise DocumentRedirect(location)
                raise Blocked("This request redirects. Inspect its final URL to check it directly.")
            if (
                response.headers.get("content-encoding", "identity").lower()
                != "identity"
            ):
                raise Blocked("Compressed responses are disabled.")
            # Decline known oversize bodies before consuming them. Still check
            # every raw chunk for concurrent transfers and unknown lengths.
            length = response.headers.get("content-length")
            if method != "HEAD" and length is not None:
                if not length.isdecimal() or len(length) > 12:
                    raise Blocked("Invalid response length.")
                if int(length) > MAX_RESOURCE_BYTES:
                    raise Blocked("Response exceeds the byte limit.")
                self.budget.check_size(int(length))
            headers = {
                key: value
                for key, value in response.headers.items()
                if key in RESPONSE_HEADERS
            }
            body = bytearray()
            async for chunk in response.aiter_raw():
                self.budget.charge_bytes(len(chunk))
                if len(body) + len(chunk) > MAX_RESOURCE_BYTES:
                    raise Blocked("Response exceeds the byte limit.")
                body.extend(chunk)
            return response.status_code, headers, bytes(body)

    async def prepare_document(self) -> None:
        """Follow only bounded same-origin HTTP redirects before Chromium navigates."""
        url = self.target.url.copy_with(raw_path=self.target.url.raw_path, fragment=None)
        visited = {str(url)}
        for _ in range(MAX_DOCUMENT_REDIRECTS + 1):
            try:
                self.initial_response = await self.fetch("GET", str(url), preflight=True)
            except DocumentRedirect as redirect:
                url = self.target.check_request(str(url.join(redirect.location)))
                url = url.copy_with(raw_path=url.raw_path, fragment=None)
                if str(url) in visited:
                    raise Blocked("Document redirect loop.")
                visited.add(str(url))
            else:
                self.document_url = str(url)
                return
        raise Blocked("Document redirect limit reached.")

    async def handle(self, route: Route) -> None:
        request = route.request
        # A fresh context permits exactly one document, regardless of how much
        # of the shared budget previous pages have used.
        initial = not self.document_started and request.resource_type == "document"
        try:
            if request.resource_type == "document" and not initial:
                raise Blocked("Extra navigations and frames are disabled.")
            if initial:
                self.document_started = True
            if initial and self.initial_response is not None:
                if request.method != "GET" or request.url != self.document_url:
                    raise Blocked("Unexpected initial document request.")
                status, headers, body = self.initial_response
                self.initial_response = None
            else:
                status, headers, body = await self.fetch(request.method, request.url)
            if initial:
                self.document_digest = sha256(body).digest()
        except (Blocked, httpx.HTTPError, httpx.InvalidURL) as exc:
            if isinstance(exc, Blocked):
                self.record_block(str(exc), request.url)
            if initial:
                self.navigation_error = exc
            await route.abort(
                "blockedbyclient" if isinstance(exc, Blocked) else "failed"
            )
            return
        if self.latency_ms:
            # Delay delivery to Chromium, never queue a new outbound request.
            await asyncio.sleep(self.latency_ms / 1000)
        await route.fulfill(status=status, headers=headers, body=body)


async def block_socket(socket: WebSocketRoute) -> None:
    # Never call connect_to_server(), even for the approved origin.
    await socket.close(code=1008, reason="WebSockets are disabled")
