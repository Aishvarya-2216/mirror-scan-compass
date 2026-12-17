"""The only path from a browser request to the approved HTTP server."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
from time import monotonic
from typing import Literal

import httpx
from anyio import CancelScope
from playwright.async_api import Route, WebSocketRoute

from .policy import Blocked, Target, origin, parse_url
from .redaction import SENSITIVE_QUERY_KEYS

MAX_REQUESTS = 40
MAX_RESOURCE_BYTES = 2 * 1024 * 1024
MAX_SCAN_BYTES = 8 * 1024 * 1024
MAX_DOCUMENT_REDIRECTS = 3
MAX_CONNECTIONS = 6
DEPENDENCY_TYPES = {
    "script": frozenset({
        "text/javascript", "application/javascript", "text/ecmascript",
        "application/ecmascript", "application/x-javascript",
    }),
    "stylesheet": frozenset({"text/css"}),
    "font": frozenset({
        "application/font-woff", "application/font-woff2", "application/vnd.ms-fontobject",
    }),
    "image": frozenset(),
}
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


@dataclass(frozen=True)
class DependencyClient:
    target: Target
    client: httpx.AsyncClient
    via_proxy: bool


class Network:
    def __init__(
        self,
        target: Target,
        client: httpx.AsyncClient,
        budget: Budget | None = None,
        *,
        via_proxy: bool = False,
        dependencies: dict[str, DependencyClient] | None = None,
    ):
        self.target = target
        self.client = client
        self.budget = budget if budget is not None else Budget()
        # The proxy receives a signed grant for this exact origin and pin.
        self.via_proxy = via_proxy
        self.dependencies = dependencies or {}
        self.connections = asyncio.Semaphore(MAX_CONNECTIONS)
        self.active_routes: set[asyncio.Task[None]] = set()
        self.closed = False
        self.last_activity = monotonic()
        self.resource_issues: dict[tuple[str, str, str], int] = {}
        self.document_url = str(target.url)
        self.initial_response: FetchResult | None = None
        self.document_started = False
        self.navigation_error: Exception | None = None
        self.document_digest: bytes | None = None
        self.latency_ms = 0
        self.allowed_after_load: frozenset[str] | None = None
        self.blocked: list[str] = []

    @property
    def in_flight(self) -> int:
        return len(self.active_routes)

    async def close(self) -> None:
        """Stop route work before closing the context and its HTTP clients."""
        self.closed = True
        pending = tuple(self.active_routes)
        for task in pending:
            task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(*pending, return_exceptions=True)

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

    def record_resource_issue(self, resource_type: str, raw_url: str, reason: str) -> None:
        try:
            authority = origin(parse_url(raw_url))
        except ValueError:
            authority = "invalid origin"
        key = (resource_type, authority, reason)
        if key in self.resource_issues or len(self.resource_issues) < MAX_REQUESTS:
            self.resource_issues[key] = self.resource_issues.get(key, 0) + 1

    async def fetch(
        self, method: str, raw_url: str, *, preflight: bool = False,
        resource_type: str | None = None, authorization: bool = False, cors_required: bool = False,
    ) -> FetchResult:
        self.budget.check_available()
        self.budget.requests += 1
        if method not in {"GET", "HEAD"}:
            raise Blocked("Only GET and HEAD are allowed.")
        try:
            url = parse_url(raw_url)
        except ValueError as exc:
            raise Blocked("Invalid request URL.") from exc
        dependency = None
        if origin(url) != origin(self.target.url):
            dependency = self.dependencies.get(origin(url))
            if dependency is None:
                raise Blocked("Cross-origin request blocked. The origin was not approved for this inspection.")
            if resource_type not in DEPENDENCY_TYPES or self.allowed_after_load is not None:
                raise Blocked("Only public scripts, stylesheets, fonts and images can use dependency origins.")
            if authorization or any(key.lower() in SENSITIVE_QUERY_KEYS for key in url.params.keys()):
                raise Blocked("A dependency request contained a credential field.")
            dependency.target.check_request(raw_url)
        if (
            self.allowed_after_load is not None
            and str(url) not in self.allowed_after_load
        ):
            raise Blocked("Request outside the permitted interaction.")

        # Connect to the pinned IP, retaining the real host for HTTP and TLS
        # certificate verification. Never forward arbitrary browser headers.
        # Via the proxy, retain the host for TLS and use the signed address pin.
        via_proxy = dependency.via_proxy if dependency else self.via_proxy
        client = dependency.client if dependency else self.client
        address = dependency.target.address if dependency else self.target.address
        request_headers = {"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"}
        if dependency:
            request_headers["Origin"] = origin(self.target.url)
        if via_proxy:
            request_url = url
            extensions: dict[str, object] | None = None
        else:
            request_url = url.copy_with(host=str(address))
            extensions = {"sni_hostname": url.raw_host.decode("ascii")}
        async with self.connections, client.stream(
            method,
            request_url,
            headers=request_headers,
            extensions=extensions,
            follow_redirects=False,
        ) as response:
            # Passing a redirect to Chromium could bypass Playwright routing.
            if 300 <= response.status_code < 400:
                if dependency:
                    raise Blocked("Dependency redirects are blocked. Use the final asset URL on the website.")
                if preflight and response.status_code in REDIRECT_STATUSES and (location := response.headers.get("location")):
                    raise DocumentRedirect(location)
                raise Blocked("This request redirects. Inspect its final URL to check it directly.")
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
            if dependency:
                if response.status_code >= 400:
                    return response.status_code, {}, b""
                assert resource_type is not None
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                valid_type = (
                    content_type in DEPENDENCY_TYPES[resource_type]
                    or (resource_type == "font" and content_type.startswith("font/"))
                    or (resource_type == "image" and content_type.startswith("image/"))
                )
                if not valid_type:
                    raise Blocked("Dependency response type does not match the requested public asset.")
                allowed_origin = response.headers.get("access-control-allow-origin")
                if allowed_origin in ("*", origin(self.target.url)):
                    headers["access-control-allow-origin"] = allowed_origin
                elif cors_required:
                    raise Blocked("The dependency response did not allow this page under CORS.")
                resource_policy = response.headers.get("cross-origin-resource-policy")
                if resource_policy in ("same-origin", "same-site", "cross-origin"):
                    headers["cross-origin-resource-policy"] = resource_policy
                headers["x-content-type-options"] = "nosniff"
            # Decline known oversize bodies before consuming them. Still check
            # every raw chunk for concurrent transfers and unknown lengths.
            length = response.headers.get("content-length")
            if method != "HEAD" and length is not None:
                if not length.isdecimal() or len(length) > 12:
                    raise Blocked("Invalid response length.")
                if int(length) > MAX_RESOURCE_BYTES:
                    raise Blocked("Response exceeds the byte limit.")
                self.budget.check_size(int(length))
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
        if self.closed:
            return
        task = asyncio.create_task(self._handle(route))
        self.active_routes.add(task)
        self.last_activity = monotonic()
        try:
            await task
        finally:
            self.active_routes.discard(task)
            self.last_activity = monotonic()

    async def _handle(self, route: Route) -> None:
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
            elif self.dependencies and not initial:
                status, headers, body = await self.fetch(
                    request.method, request.url,
                    resource_type=request.resource_type,
                    authorization="authorization" in request.headers,
                    cors_required=(request.headers.get("sec-fetch-mode") == "cors"
                                   or "origin" in request.headers),
                )
            else:
                status, headers, body = await self.fetch(request.method, request.url)
            if not initial and status >= 400:
                self.record_resource_issue(request.resource_type, request.url, f"HTTP {status}")
            if initial:
                self.document_digest = sha256(body).digest()
        except (Blocked, httpx.HTTPError, httpx.InvalidURL) as exc:
            if isinstance(exc, Blocked):
                self.record_block(str(exc), request.url)
            if initial:
                self.navigation_error = exc
            else:
                self.record_resource_issue(
                    request.resource_type, request.url,
                    str(exc) if isinstance(exc, Blocked) else "Network request failed",
                )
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
