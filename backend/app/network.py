"""The only path from a browser request to the approved HTTP server."""

import asyncio
import ipaddress
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
import re
from hashlib import sha256
from time import monotonic
from typing import Literal

import httpx
from anyio import CancelScope
from playwright.async_api import Route, WebSocketRoute
from pydantic import BaseModel

from .asset_routes import ChromiumRoute, DependencyRedirect, RedirectHop, request_key
from .browser_state import BrowserState
from .clerk_bootstrap import blocked_bootstrap_reason
from .models import MAX_URL_LENGTH
from .policy import AZURE_PLATFORM_IP, Blocked, Target, origin, parse_url
from .redaction import SENSITIVE_QUERY_KEYS
from .url_safety import UnsafeUrlError, canonicalise_public_url

MAX_REQUESTS = 40
MAX_RESOURCE_BYTES = 2 * 1024 * 1024
MAX_SCAN_BYTES = 8 * 1024 * 1024
MAX_DOCUMENT_REDIRECTS = 3
MAX_DEPENDENCY_REDIRECTS = 3
MAX_CONNECTIONS = 12
MAX_LIVE_REQUESTS = 120
MAX_LIVE_BYTES = 24 * 1024 * 1024
MAX_LIVE_INTERCEPTIONS = 480
MEDIA_CHUNK_BYTES = 512 * 1024
MAX_CACHE_BYTES = 2 * 1024 * 1024
MAX_ASSET_RETRIES = 3
MAX_RETRIES_PER_ASSET = 2
ASSET_RETRY_TIMEOUT_SECONDS = 3.5
ASSET_RETRY_BACKOFF_SECONDS = 0.25
CACHE_TYPES = frozenset({'script', 'stylesheet', 'font'})
_PERSISTENT_TRANSPORT_RE = re.compile(
    r"(?:/socket\.io(?:/|$)|/engine\.io(?:/|$)|/sockjs(?:/|$)|/signalr(?:/|$)"
    r"|/_stcore/stream|/event-stream|/sse(?:/|$)|/long[-_]?poll)",
    re.IGNORECASE,
)
_PERSISTENT_QUERY_RE = re.compile(r"(?:^|&)(?:transport=(?:polling|websocket)|eio=\d)", re.IGNORECASE)


def is_persistent_transport(resource_type: str | None, raw_url: str) -> bool:
    """Identify streaming/long-poll transports that stay open beyond page readiness."""
    rtype = (resource_type or "").lower()
    if rtype in {"eventsource", "websocket"}:
        return True
    if rtype not in {"xhr", "fetch", "other", ""}:
        return False
    try:
        parsed = httpx.URL(raw_url)
    except (httpx.InvalidURL, ValueError):
        return False
    return bool(
        _PERSISTENT_TRANSPORT_RE.search(parsed.path or "")
        or _PERSISTENT_QUERY_RE.search(parsed.query.decode("ascii", "ignore") if parsed.query else "")
    )
MAX_MEDIA_CHUNKS = 6
MAX_MEDIA_CHUNKS_PER_SOURCE = 3
MAX_MEDIA_ATTEMPTS = 10
MAX_MEDIA_ATTEMPTS_PER_SOURCE = 4
MEDIA_TYPES = frozenset({"video/mp4", "video/webm", "video/ogg", "audio/mp4", "audio/mpeg", "audio/ogg", "audio/wav", "audio/webm"})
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
    "media": MEDIA_TYPES,
}
CREDENTIAL_QUERY_KEYS = SENSITIVE_QUERY_KEYS
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
FetchResult = tuple[int, dict[str, str], bytes]

# Origins of known authentication provider SDKs. These are recognised by
# host pattern (not by website), so the mechanism applies to any site using
# Clerk, Auth0, Firebase or Supabase without hardcoding per-site origins.
# SDKs are loaded read-only (GET only); no credentials are ever submitted.
AUTH_SDK_ORIGIN_PATTERNS: tuple[str, ...] = (
    r"^https?://cdn\.clerk\.com(?::\d{1,5})?$",
    r"^https?://cdn\.auth0\.com(?::\d{1,5})?$",
    r"^https?://www\.gstatic\.com(?::\d{1,5})?$",
    r"^https?://[\w-]+\.supabase\.co(?::\d{1,5})?$",
)
_AUTH_SDK_ORIGIN_RES = [re.compile(p) for p in AUTH_SDK_ORIGIN_PATTERNS]

# Analytics and telemetry origins whose POST/other non-passive requests are
# optional tracking beacons. They are silently dropped without counting as
# scan failures or resource issues, because blocking them does not affect
# page functionality or correctness. GET requests to these origins still go
# through normal dependency approval.
ANALYTICS_ORIGINS: frozenset[str] = frozenset({
    "https://www.google-analytics.com",
    "https://analytics.google.com",
    "https://www.googletagmanager.com",
    "https://googleads.g.doubleclick.net",
    "https://pagead2.googlesyndication.com",
    "https://stats.g.doubleclick.net",
    "https://ep1.adtrafficquality.google",
})

# Paths that must never be reached through the auth SDK read-only allowance:
# credential submission, MFA, token exchange, session management.
AUTH_SDK_BLOCKED_PATHS: tuple[str, ...] = (
    "/oauth/token",
    "/oauth/authorize",
    "/mfa",
    "/multifactor",
    "/verify",
    "/signin",
    "/login",
    "/logout",
    "/session",
    "/token",
)


def is_auth_sdk_origin(raw_origin: str) -> bool:
    """Return True if an origin hosts a recognised authentication provider SDK."""
    return any(pattern.fullmatch(raw_origin) for pattern in _AUTH_SDK_ORIGIN_RES)


def is_auth_sdk_blocked_path(raw_path: str) -> bool:
    """Return True if a path performs auth state changes and must be blocked."""
    path = raw_path.lower()
    return any(path.startswith(blocked) for blocked in AUTH_SDK_BLOCKED_PATHS)


async def _resolve_public_ipv4(host: str, port: int) -> str | None:
    """Resolve an auth SDK CDN to a safe public IPv4 address."""
    try:
        records = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_INET)
    except OSError:
        return None
    addresses = {ipaddress.IPv4Address(record[4][0]) for record in records}
    safe = [ip for ip in addresses if ip.is_global and not ip.is_multicast and ip != AZURE_PLATFORM_IP]
    if not safe:
        return None
    return str(min(safe, key=lambda ip: int(ip)))


async def _approve_auth_sdk_origin(url: httpx.URL) -> Target | None:
    """Resolve an auth SDK CDN for the current scan without per-site approval."""
    ip = await _resolve_public_ipv4(url.host, url.port or 443)
    if ip is None:
        return None
    return Target(url, ipaddress.IPv4Address(ip))

# Do not relay cookies, redirect instructions, connection hints or reporting URLs.
RESPONSE_HEADERS = {
    "content-type",
    "content-security-policy",
    "x-content-type-options",
    "x-frame-options",
    "x-robots-tag",
    "referrer-policy",
}


ResourceIssueKind = Literal[
    "approval_required", "policy_restricted", "scanner_limit", "target_defect",
    "target_access_restricted", "transport_failure", "non_passive_method",
]


def classify_http_status(status: int) -> ResourceIssueKind:
    """Classify an HTTP error status as a target-side issue.

    401/403/407/429 indicate access restrictions imposed by the target (bot
    protection, authentication, rate limiting). 5xx responses indicate a target
    server defect. Neither is a scanner defect.
    """
    if status in {401, 403, 407, 429}:
        return "target_access_restricted"
    if 500 <= status < 600:
        return "target_defect"
    return "target_defect"


class ResourceEvidence(BaseModel):
    resource_type: str
    method: str
    url: str
    kind: ResourceIssueKind
    reason: str
    count: int


class ResourceRefusal(Blocked):
    def __init__(self, reason: str, kind: ResourceIssueKind):
        super().__init__(reason)
        self.kind = kind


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
    request_limit: int | None = None
    byte_limit: int | None = None
    intercepts: int = 0
    cache_hits: int = 0
    asset_retries: int = 0
    asset_recoveries: int = 0
    document_retries: int = 0
    document_recoveries: int = 0
    cache_bytes: int = 0
    asset_cache: dict[tuple[str, str, str, bool], tuple[float, FetchResult]] = field(default_factory=dict)

    def cached_asset(self, key: tuple[str, str, str, bool]) -> FetchResult | None:
        item = self.asset_cache.get(key)
        if item and item[0] > monotonic():
            self.cache_hits += 1
            return item[1]
        return None

    def remember_asset(self, key: tuple[str, str, str, bool], result: FetchResult, max_age: int) -> None:
        size = len(result[2])
        if key not in self.asset_cache and 0 < size <= MAX_CACHE_BYTES - self.cache_bytes and len(self.asset_cache) < 64:
            self.asset_cache[key] = (monotonic() + max_age, result)
            self.cache_bytes += size

    def intercept(self) -> None:
        self.intercepts += 1
        if self.intercepts > MAX_LIVE_INTERCEPTIONS:
            self.stopped_by = "requests"
            raise BudgetExceeded("Browser request-attempt limit reached.")

    def check_available(self) -> None:
        if self.bytes_read >= (self.byte_limit or MAX_SCAN_BYTES):
            self.stopped_by = "bytes"
        elif self.requests >= (self.request_limit or MAX_REQUESTS) and not self.stopped_by:
            self.stopped_by = "requests"
        if self.stopped_by:
            raise BudgetExceeded("Scan request or byte limit reached.")

    def check_size(self, size: int) -> None:
        if self.stopped_by == "bytes" or self.bytes_read + size > (self.byte_limit or MAX_SCAN_BYTES):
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
    renew: Callable[[], httpx.AsyncClient] | None = None
    renew_after: float = float("inf")

    @asynccontextmanager
    async def connection_client(self, *, fresh: bool = False) -> AsyncIterator[httpx.AsyncClient]:
        if self.renew is not None and (fresh or monotonic() >= self.renew_after):
            async with self.renew() as connection:
                yield connection
        else:
            yield self.client


class Network:
    def __init__(
        self,
        target: Target,
        client: httpx.AsyncClient,
        budget: Budget | None = None,
        *,
        via_proxy: bool = False,
        observe_dependencies: bool = False,
        dependencies: dict[str, DependencyClient] | None = None,
        primary_scope: DependencyClient | None = None,
        browser_state: BrowserState | None = None,
        document_timeout: float = 5.0,
    ):
        self.target = target
        self.client = client
        self.budget = budget if budget is not None else Budget()
        # The proxy receives a signed grant for this exact origin and pin.
        self.via_proxy = via_proxy
        self.primary_scope = primary_scope
        self.dependencies = dependencies or {}
        self.observe_dependencies = observe_dependencies
        self.browser_state = browser_state
        self.document_timeout = document_timeout
        self.connections = asyncio.Semaphore(MAX_CONNECTIONS)
        self.media_connection = asyncio.Semaphore(1)
        self.media_chunks = 0
        self.media_attempts = 0
        self.media_chunks_by_url: dict[str, int] = {}
        self.media_attempts_by_url: dict[str, int] = {}
        self.asset_retries_by_url: dict[str, int] = {}
        self.auth_dependency_blocked_at: float | None = None
        self.auth_dependency_blocked_reason: str | None = None
        self.critical_dependency_blocked_at: float | None = None
        self.persistent_transport_seen = False
        self.persistent_transport_blocked = False
        self.active_routes: set[asyncio.Task[None]] = set()
        self.background_routes: set[asyncio.Task[None]] = set()
        self.closed = False
        self.last_activity = monotonic()
        self.dependency_suggestions: dict[str, set[str]] = {}
        self.resource_issues: dict[tuple[str, str, str], int] = {}
        self.resource_evidence: dict[tuple[str, str, str, ResourceIssueKind, str], int] = {}
        self.document_url = str(target.url)
        self.initial_response: FetchResult | None = None
        self.document_started = False
        self.navigation_error: Exception | None = None
        self.document_digest: bytes | None = None
        self.latency_ms = 0
        self.allowed_after_load: frozenset[str] | None = None
        self.blocked: list[str] = []
        self.denied_urls: set[str] = set()

    @property
    def in_flight(self) -> int:
        return len(self.active_routes)

    @property
    def blocking_in_flight(self) -> int:
        """In-flight requests excluding persistent streaming/long-poll transports."""
        return len(self.active_routes - self.background_routes)

    @property
    def background_in_flight(self) -> int:
        return len(self.background_routes)

    async def close(self) -> None:
        """Stop route work before closing the context and its HTTP clients."""
        self.closed = True
        await self.freeze()

    async def freeze(self) -> None:
        """Deny new requests and cancel in-flight transports before a local action."""
        self.allowed_after_load = frozenset()
        pending = tuple(self.active_routes)
        for task in pending:
            task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(*pending, return_exceptions=True)

    async def block_websocket(self, socket: WebSocketRoute) -> None:
        # WebSockets are optional resources — block them silently without
        # counting as a scan failure. Core functionality should not depend on
        # WebSocket connections within a bounded passive scan.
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

    def record_resource_issue(
        self, resource_type: str, method: str, raw_url: str, reason: str, kind: ResourceIssueKind,
    ) -> None:
        try:
            parsed = parse_url(raw_url)
            authority = origin(parsed)
            safe_url = (authority + parsed.path)[:MAX_URL_LENGTH]
        except ValueError:
            authority = safe_url = "invalid origin"
        key = (resource_type, authority, reason)
        if key in self.resource_issues or len(self.resource_issues) < MAX_REQUESTS:
            self.resource_issues[key] = self.resource_issues.get(key, 0) + 1
        evidence_key = (resource_type, method, safe_url, kind, reason)
        if evidence_key in self.resource_evidence or len(self.resource_evidence) < MAX_REQUESTS:
            self.resource_evidence[evidence_key] = self.resource_evidence.get(evidence_key, 0) + 1

    def _suggest_dependency(self, url: httpx.URL, resource_type: str | None) -> None:
        if resource_type not in DEPENDENCY_TYPES or len(self.dependency_suggestions) >= MAX_REQUESTS:
            return
        try:
            approved_format = canonicalise_public_url(origin(url), require_https=True).origin
        except UnsafeUrlError:
            return
        assert resource_type is not None
        self.dependency_suggestions.setdefault(approved_format, set()).add(resource_type)

    def _dependency_redirect(
        self, response: httpx.Response, url: httpx.URL, resource_type: str,
        visited: frozenset[str] | None,
    ) -> DependencyRedirect:
        locations = response.headers.get_list("location")
        if response.status_code not in REDIRECT_STATUSES or len(locations) != 1:
            raise Blocked("Dependency redirect has no single valid destination.")
        location = locations[0]
        if not location or len(location) > MAX_URL_LENGTH or re.search(r"[\x00-\x20\x7f\\]", location):
            raise Blocked("Dependency redirect has an invalid destination.")
        try:
            destination = parse_url(str(url.join(location)))
        except (ValueError, httpx.InvalidURL) as exc:
            raise Blocked("Dependency redirect has an invalid destination.") from exc
        destination_origin = origin(destination)
        # Reports include only the origin. Paths, query values and fragments can contain secrets.
        if destination.scheme != "https" or destination_origin not in self.dependencies:
            self._suggest_dependency(destination, resource_type)
            raise ResourceRefusal(
                f"Dependency redirect destination is outside the approved HTTPS origins · {destination_origin}",
                "approval_required",
            )
        if any(key.lower() in CREDENTIAL_QUERY_KEYS for key in destination.params):
            raise Blocked(f"Dependency redirect destination contains a credential field · {destination_origin}")
        if visited is None or len(visited) >= MAX_DEPENDENCY_REDIRECTS:
            raise Blocked(f"Dependency redirect limit reached · {destination_origin}")
        chain = visited | {request_key(url)}
        destination_key = request_key(destination)
        if destination_key in chain:
            raise Blocked(f"Dependency redirect loop · {destination_origin}")
        return DependencyRedirect(
            response.status_code, {"location": destination_key}, RedirectHop(destination_key, resource_type, chain),
        )

    @staticmethod
    def _dependency_headers(
        response: httpx.Response, cors_origin: str, cors_required: bool,
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        allowed_origin = response.headers.get("access-control-allow-origin")
        if allowed_origin in ("*", cors_origin):
            headers["access-control-allow-origin"] = allowed_origin
        elif cors_required:
            raise Blocked("The dependency response did not allow this page under CORS.")
        resource_policy = response.headers.get("cross-origin-resource-policy")
        if resource_policy in ("same-origin", "same-site", "cross-origin"):
            headers["cross-origin-resource-policy"] = resource_policy
        return headers

    async def fetch(
        self, method: str, raw_url: str, *, preflight: bool = False,
        resource_type: str | None = None, authorization: bool = False, cors_required: bool = False,
        visited: frozenset[str] | None = None, request_origin: str | None = None,
        media_range: str | None = None, fresh_transport: bool = False,
        body_empty: bool = True, follow_document_redirects: bool = False,
        redirect_chain: frozenset[str] = frozenset(), timeout: float | None = None,
    ) -> FetchResult:
        # Silent drop of optional analytics POST beacons — they do not affect
        # page functionality and must not count as scan failures, resource
        # issues, or budget consumption. GET requests to these origins still
        # follow normal dependency approval.
        try:
            _analytics_url = parse_url(raw_url)
        except ValueError:
            _analytics_url = None
        if method == "POST" and _analytics_url is not None and origin(_analytics_url) in ANALYTICS_ORIGINS:
            return 204, {}, b""
        # Local policy refusals have their own cap, so an unapproved analytics
        # fan-out cannot consume the outbound allocation for first-party scripts.
        if self.budget.request_limit is None:
            self.budget.check_available()
            self.budget.requests += 1
        else:
            self.budget.intercept()
        if method == "POST" and self.browser_state and self.browser_state.clerk_bootstrap is not None:
            clerk = self.browser_state.clerk_bootstrap
            initiating = request_origin or origin(self.target.url)
            if clerk.can_bootstrap(
                initiating_origin=initiating,
                method=method,
                raw_url=raw_url,
                body_empty=body_empty,
            ):
                try:
                    bootstrap_url = parse_url(raw_url)
                except ValueError as exc:
                    raise Blocked("Invalid request URL.") from exc
                dependency = self.dependencies.get(origin(bootstrap_url))
                if dependency is not None:
                    dependency.target.check_request(raw_url)
                    clerk.consume_bootstrap()
                    return await self._dispatch_clerk_bootstrap(dependency, bootstrap_url, initiating)
        if method not in {"GET", "HEAD"}:
            reason = blocked_bootstrap_reason(raw_url, self.dependencies) if method == "POST" else None
            if reason is not None:
                if self.auth_dependency_blocked_at is None:
                    self.auth_dependency_blocked_at = monotonic()
                self.auth_dependency_blocked_reason = reason
            elif is_persistent_transport(resource_type, raw_url):
                self.persistent_transport_seen = True
                self.persistent_transport_blocked = True
            raise ResourceRefusal(reason or "Only GET and HEAD are allowed.", "non_passive_method")
        try:
            url = parse_url(raw_url)
        except ValueError as exc:
            raise Blocked("Invalid request URL.") from exc
        dependency = None
        clerk_followup = False
        if origin(url) != origin(self.target.url):
            dependency = self.dependencies.get(origin(url))
            if dependency is None:
                self._suggest_dependency(url, resource_type)
                if resource_type in {"stylesheet", "script"} and self.critical_dependency_blocked_at is None:
                    self.critical_dependency_blocked_at = monotonic()
                raise ResourceRefusal(
                    "Cross-origin request blocked. The origin was not approved for this inspection.",
                    "approval_required" if resource_type in DEPENDENCY_TYPES else "policy_restricted",
                )
            clerk_state = self.browser_state.clerk_bootstrap if self.browser_state else None
            if (
                clerk_state is not None
                and method == "GET"
                and resource_type in {"fetch", "xhr"}
                and clerk_state.allows_followup_get(
                    initiating_origin=request_origin or origin(self.target.url),
                    method=method,
                    url=url,
                )
            ):
                clerk_followup = True
            else:
                if resource_type not in DEPENDENCY_TYPES or self.allowed_after_load is not None:
                    raise Blocked("Only public scripts, stylesheets, fonts, images and media can use dependency origins.")
                if authorization or any(key.lower() in CREDENTIAL_QUERY_KEYS for key in url.params):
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
        scope = dependency or self.primary_scope
        client_scope = scope.connection_client(fresh=fresh_transport) if scope else nullcontext(self.client)
        address = dependency.target.address if dependency else self.target.address
        request_headers = {"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"}
        if fresh_transport:
            request_headers["Connection"] = "close"
        session_cookie = self.browser_state.cookie_header(url) if self.browser_state and not dependency else None
        if session_cookie:
            request_headers["Cookie"] = session_cookie
        requested_range: tuple[int, int] | None = None
        limited_media = self.budget.request_limit is not None and resource_type == "media"
        media_source_key = origin(url) + url.path
        if limited_media:
            source_attempts = self.media_attempts_by_url.get(media_source_key, 0)
            source_chunks = self.media_chunks_by_url.get(media_source_key, 0)
            if source_chunks >= MAX_MEDIA_CHUNKS_PER_SOURCE or self.media_chunks >= MAX_MEDIA_CHUNKS:
                raise ResourceRefusal("The page reached the bounded media sample limit.", "scanner_limit")
            if source_attempts >= MAX_MEDIA_ATTEMPTS_PER_SOURCE or self.media_attempts >= MAX_MEDIA_ATTEMPTS:
                raise ResourceRefusal("The page reached the bounded media attempt limit.", "scanner_limit")
            self.media_attempts += 1
            self.media_attempts_by_url[media_source_key] = source_attempts + 1
            if media_range is not None:
                match = re.fullmatch(r"bytes=(\d{1,12})-(\d{0,12})", media_range)
                if match is None or method != "GET":
                    raise Blocked("Only one explicit bounded media range is supported.")
                start = int(match[1])
                end = min(int(match[2]) if match[2] else start + MEDIA_CHUNK_BYTES - 1,
                          start + MEDIA_CHUNK_BYTES - 1)
                if end < start:
                    raise Blocked("The media range is invalid.")
                requested_range = start, end
                request_headers["Range"] = f"bytes={start}-{end}"
        cors_origin = "null" if visited and request_origin == "null" else origin(self.target.url)
        if dependency:
            request_headers["Origin"] = cors_origin
        cache_key = None
        if (
            self.budget.request_limit is not None and method == "GET" and resource_type in CACHE_TYPES
            and not authorization and not clerk_followup and self.allowed_after_load is None
            and (self.browser_state is None or dependency is not None)
            and not any(key.lower() in CREDENTIAL_QUERY_KEYS for key in url.params)
        ):
            assert resource_type is not None
            cache_key = str(url), resource_type, cors_origin, cors_required
            if (cached := self.budget.cached_asset(cache_key)) is not None:
                return cached
        if via_proxy:
            request_url = url
            extensions: dict[str, object] | None = None
        else:
            request_url = url.copy_with(host=str(address))
            extensions = {"sni_hostname": url.raw_host.decode("ascii")}
        if session_cookie:
            extensions = {**(extensions or {}), "mirror_session_cookie": True}
        media_slot = self.media_connection if resource_type == "media" else nullcontext()
        async with media_slot, self.connections, client_scope as client, self._outbound(
            client,
            method,
            request_url,
            limited_media=limited_media,
            headers=request_headers,
            extensions=extensions,
            follow_redirects=False,
            **({"timeout": httpx.Timeout(timeout)} if timeout is not None else {}),
        ) as response:
            if self.browser_state is not None and not dependency:
                self.browser_state.receive(url, response)
            if 300 <= response.status_code < 400:
                if dependency:
                    assert resource_type is not None
                    redirect = self._dependency_redirect(response, url, resource_type, visited)
                    try:
                        redirect.headers.update(self._dependency_headers(response, cors_origin, cors_required))
                    except Blocked as exc:
                        destination_origin = origin(httpx.URL(redirect.hop.destination))
                        raise Blocked(f"{exc} Redirect destination · {destination_origin}") from exc
                    raise redirect
                if preflight and response.status_code in REDIRECT_STATUSES and (location := response.headers.get("location")):
                    raise DocumentRedirect(location)
                if (
                    follow_document_redirects
                    and response.status_code in REDIRECT_STATUSES
                    and (location := response.headers.get("location"))
                ):
                    try:
                        destination = self.target.check_request(str(url.join(location)))
                    except (Blocked, ValueError) as exc:
                        raise Blocked(f"Document redirect destination is not permitted · {origin(url)}") from exc
                    destination_key = str(destination)
                    if destination_key in redirect_chain or len(redirect_chain) >= MAX_DOCUMENT_REDIRECTS:
                        raise Blocked("Document redirect limit reached.")
                    self.document_url = destination_key
                    return await self.fetch(
                        "GET",
                        destination_key,
                        follow_document_redirects=True,
                        redirect_chain=redirect_chain | {destination_key},
                        timeout=timeout,
                    )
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
                if clerk_followup:
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if content_type != "application/json":
                        raise Blocked("Clerk follow-up read did not return JSON.")
                    headers.update(self._dependency_headers(response, cors_origin, cors_required))
                    headers["x-content-type-options"] = "nosniff"
                    headers["cache-control"] = "no-store"
                else:
                    assert resource_type is not None
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    valid_type = (
                        content_type in DEPENDENCY_TYPES[resource_type]
                        or (resource_type == "font" and content_type.startswith("font/"))
                        or (resource_type == "image" and content_type.startswith("image/"))
                    )
                    if not valid_type:
                        raise Blocked("Dependency response type does not match the requested public asset.")
                    headers.update(self._dependency_headers(response, cors_origin, cors_required))
                    headers["x-content-type-options"] = "nosniff"
            body_limit = MAX_RESOURCE_BYTES
            if limited_media and response.status_code < 400:
                mime = headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if mime not in MEDIA_TYPES:
                    raise ResourceRefusal("The requested media source did not return audio or video.", "target_defect")
            if requested_range is not None and response.status_code < 400:
                start, end = requested_range
                content_range = response.headers.get("content-range", "")
                match = re.fullmatch(r"bytes (\d{1,12})-(\d{1,12})/(\d{1,12})", content_range)
                if (
                    response.status_code != 206 or match is None
                    or int(match[1]) != start or not start <= int(match[2]) <= end
                    or int(match[3]) <= int(match[2])
                ):
                    raise ResourceRefusal("The media server did not return a valid bounded range.", "target_defect")
                body_limit = int(match[2]) - start + 1
                headers["content-range"] = content_range
                headers["accept-ranges"] = "bytes"
            # Decline known oversize bodies before consuming them. Still check
            # every raw chunk for concurrent transfers and unknown lengths.
            length = response.headers.get("content-length")
            if method != "HEAD" and length is not None:
                if not length.isdecimal() or len(length) > 12:
                    raise Blocked("Invalid response length.")
                if int(length) > body_limit:
                    raise ResourceRefusal("Response exceeds the byte limit.", "scanner_limit")
                self.budget.check_size(int(length))
            body = bytearray()
            async for chunk in response.aiter_raw():
                self.budget.charge_bytes(len(chunk))
                if len(body) + len(chunk) > body_limit:
                    raise ResourceRefusal("Response exceeds the byte limit.", "scanner_limit")
                body.extend(chunk)
            if "content-range" in headers and len(body) != body_limit:
                raise ResourceRefusal("The media range body did not match its declared length.", "target_defect")
            if limited_media and response.status_code < 400:
                self.media_chunks += 1
                self.media_chunks_by_url[media_source_key] = (
                    self.media_chunks_by_url.get(media_source_key, 0) + 1
                )
            result = response.status_code, headers, bytes(body)
            if cache_key and response.status_code == 200 and "set-cookie" not in response.headers:
                controls = {part.strip().lower() for part in response.headers.get("cache-control", "").split(",")}
                age = next((part[8:] for part in controls if re.fullmatch(r"max-age=\d{1,9}", part)), "0")
                varied = {part.strip().lower() for part in response.headers.get("vary", "").split(",")} - {""}
                if (
                    (dependency is None or "public" in controls)
                    and not controls.intersection({"private", "no-store", "no-cache"})
                    and not any(part.startswith(("private=", "no-cache=")) for part in controls)
                    and varied <= {"accept-encoding"} and int(age) > 0
                ):
                    self.budget.remember_asset(cache_key, result, min(int(age), 60))
            return result

    async def _dispatch_clerk_bootstrap(
        self, dependency: DependencyClient, url: httpx.URL, cors_origin: str,
    ) -> FetchResult:
        """Execute a single authorized, bodyless POST /v1/dev_browser with zero redirects or retries."""
        assert self.browser_state is not None and self.browser_state.clerk_bootstrap is not None
        if self.budget.request_limit is not None:
            self.budget.check_available()
            self.budget.requests += 1
        request_headers = {
            "Host": url.netloc.decode("ascii"),
            "Origin": cors_origin,
            "Accept-Encoding": "identity",
            "Content-Length": "0",
            "Connection": "close",
        }
        if dependency.via_proxy:
            request_url = url
            extensions: dict[str, object] | None = None
        else:
            request_url = url.copy_with(host=str(dependency.target.address))
            extensions = {"sni_hostname": url.raw_host.decode("ascii")}
        async with self.connections, dependency.connection_client(fresh=True) as client, client.stream(
            "POST", request_url, headers=request_headers, extensions=extensions, follow_redirects=False,
        ) as response:
            if 300 <= response.status_code < 400:
                raise Blocked("Clerk bootstrap redirects are disabled.")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise Blocked("Compressed responses are disabled.")
            body = bytearray()
            async for chunk in response.aiter_raw():
                self.budget.charge_bytes(len(chunk))
                if len(body) + len(chunk) > 64 * 1024:
                    raise ResourceRefusal("Clerk bootstrap response exceeds limit.", "scanner_limit")
                body.extend(chunk)
            payload = bytes(body)
            if 200 <= response.status_code < 300:
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type != "application/json":
                    raise Blocked("Clerk bootstrap response did not return JSON.")
                self.browser_state.clerk_bootstrap.record_response(response.headers, payload)
            headers: dict[str, str] = {
                key: value for key, value in response.headers.items() if key in RESPONSE_HEADERS
            }
            headers.update(self._dependency_headers(response, cors_origin, True))
            headers["cache-control"] = "no-store"
            headers["x-content-type-options"] = "nosniff"
            if db_jwt := response.headers.get("clerk-db-jwt"):
                headers["clerk-db-jwt"] = db_jwt
            return response.status_code, headers, payload

    def _outbound(self, client: httpx.AsyncClient, method: str, url: httpx.URL, *, limited_media: bool, **kwargs):
        if limited_media:
            source_key = origin(url) + url.path
            if (
                self.media_chunks >= MAX_MEDIA_CHUNKS
                or self.media_chunks_by_url.get(source_key, 0) >= MAX_MEDIA_CHUNKS_PER_SOURCE
            ):
                raise ResourceRefusal("The page reached the bounded media sample limit.", "scanner_limit")
        if self.budget.request_limit is not None:
            self.budget.check_available()
            self.budget.requests += 1
        return client.stream(method, url, **kwargs)

    async def fetch_browser_asset(self, method: str, url: str, *, resource_type: str, **kwargs) -> FetchResult:
        try:
            return await self.fetch(method, url, resource_type=resource_type, **kwargs)
        except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            # Retry only static anonymous GETs on a transport interruption.
            # The new attempt repeats policy validation and charges the same budget.
            if (
                self.budget.request_limit is None or method != "GET" or resource_type not in CACHE_TYPES
                or (self.browser_state is not None and origin(httpx.URL(url)) == self.browser_state.origin)
                or kwargs.get("authorization") or self.budget.asset_retries >= MAX_ASSET_RETRIES
            ):
                raise
            asset_key = url.split("?", 1)[0]
            last_error: Exception = exc
            while (
                self.budget.asset_retries < MAX_ASSET_RETRIES
                and self.asset_retries_by_url.get(asset_key, 0) < MAX_RETRIES_PER_ASSET
            ):
                self.budget.asset_retries += 1
                self.asset_retries_by_url[asset_key] = self.asset_retries_by_url.get(asset_key, 0) + 1
                await asyncio.sleep(ASSET_RETRY_BACKOFF_SECONDS)
                try:
                    async with asyncio.timeout(ASSET_RETRY_TIMEOUT_SECONDS):
                        result = await self.fetch(method, url, resource_type=resource_type, fresh_transport=True, **kwargs)
                except TimeoutError:
                    raise last_error from None
                except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as retry_exc:
                    last_error = retry_exc
                    continue
                if 200 <= result[0] < 300:
                    self.budget.asset_recoveries += 1
                return result
            raise last_error

    async def fetch_document(self, url: str) -> FetchResult:
        try:
            return await self.fetch("GET", url, preflight=True)
        except (httpx.ReadError, httpx.RemoteProtocolError) as exc:
            # Retry one anonymous document per scan, within the existing
            # document deadline and budget. Each attempt checks the same pin.
            if self.browser_state is not None or self.budget.request_limit is None or self.budget.document_retries:
                raise
            self.budget.document_retries += 1
            try:
                async with asyncio.timeout(1.2):
                    result = await self.fetch("GET", url, preflight=True, fresh_transport=True)
            except TimeoutError:
                raise exc from None
            if 200 <= result[0] < 300:
                self.budget.document_recoveries += 1
            return result

    async def prepare_document(self) -> None:
        """Follow only bounded same-origin HTTP redirects before Chromium navigates."""
        url = self.target.url.copy_with(raw_path=self.target.url.raw_path, fragment=None)
        visited = {str(url)}
        for _ in range(MAX_DOCUMENT_REDIRECTS + 1):
            if self.observe_dependencies and any(key.lower() in CREDENTIAL_QUERY_KEYS for key in url.params):
                raise Blocked("A public document URL contained an authentication or signature parameter.")
            try:
                self.initial_response = await self.fetch_document(str(url))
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

    async def handle(self, route: Route | ChromiumRoute) -> None:
        if self.closed:
            return
        task = asyncio.create_task(self._handle(route))
        self.active_routes.add(task)
        background = is_persistent_transport(route.request.resource_type, route.request.url)
        if background:
            self.background_routes.add(task)
            self.persistent_transport_seen = True
        else:
            self.last_activity = monotonic()
        try:
            await task
        finally:
            self.active_routes.discard(task)
            self.background_routes.discard(task)
            if not background:
                self.last_activity = monotonic()

    async def _handle(self, route: Route | ChromiumRoute) -> None:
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
            elif initial and self.observe_dependencies and any(
                key.lower() in CREDENTIAL_QUERY_KEYS for key in httpx.URL(request.url).params
            ):
                raise Blocked("A public document URL contained an authentication or signature parameter.")
            elif (self.dependencies or self.observe_dependencies) and not initial:
                if isinstance(route, ChromiumRoute):
                    body_empty = not route.request.has_post_data
                else:
                    body_empty = not route.request.post_data_buffer
                status, headers, body = await self.fetch_browser_asset(
                    request.method, request.url,
                    resource_type=request.resource_type,
                    authorization="authorization" in request.headers,
                    cors_required=(request.headers.get("sec-fetch-mode") == "cors"
                                   or "origin" in request.headers),
                    visited=route.visited if isinstance(route, ChromiumRoute) else None,
                    request_origin=request.headers.get("origin"),
                    media_range=request.headers.get("range") if request.resource_type == "media" else None,
                    body_empty=body_empty,
                )
            else:
                status, headers, body = await self.fetch(
                    request.method, request.url, follow_document_redirects=initial,
                    redirect_chain=frozenset({str(request.url)}) if initial else frozenset(),
                    timeout=self.document_timeout if initial else None,
                )
            if not initial and status >= 400:
                self.record_resource_issue(
                    request.resource_type, request.method, request.url, f"HTTP {status}",
                    classify_http_status(status),
                )
            if initial:
                self.document_digest = sha256(body).digest()
        except DependencyRedirect as redirect:
            assert isinstance(route, ChromiumRoute)
            await route.redirect(redirect)
            return
        except (Blocked, httpx.HTTPError, httpx.InvalidURL) as exc:
            if isinstance(exc, Blocked):
                if len(self.denied_urls) < MAX_REQUESTS:
                    self.denied_urls.add(request.url)
                evidence_url = request.url
                if isinstance(route, ChromiumRoute) and route.visited:
                    evidence_url = origin(httpx.URL(request.url)) + "/"
                self.record_block(str(exc), evidence_url)
            if initial:
                self.navigation_error = exc
            else:
                self.record_resource_issue(
                    request.resource_type, request.method, request.url,
                    str(exc) if isinstance(exc, Blocked) else f"Network request failed ({type(exc).__name__})",
                    exc.kind if isinstance(exc, ResourceRefusal) else
                    "scanner_limit" if isinstance(exc, BudgetExceeded) else
                    "policy_restricted" if isinstance(exc, Blocked) else "transport_failure",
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
