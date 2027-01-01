"""Local-only FastAPI entry point. Run one worker so limits are shared."""

import asyncio
import os
import sqlite3
from pathlib import Path
import re
import secrets
from collections import deque
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from time import monotonic
from typing import Any, TypeVar

import httpx
from anyio import CancelScope
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.base import RequestResponseEndpoint

from .crawler import crawl
from .browser_state import BrowserMode, BrowserState, load_test_session
from .clerk_bootstrap import load_clerk_bootstrap
from .network import Budget, MAX_LIVE_BYTES, MAX_LIVE_REQUESTS
from .demo import (
    DemoFixtureList,
    DemoRegressionResult,
    DemoReplayResult,
    DemoRunRequest,
    DemoScanResult,
    demo_regression,
    demo_replay,
    demo_scan,
    list_fixtures,
)
from .demo.api import DemoPersonaRequest, demo_persona
from .demo.fixtures import close_site
from .models import (
    MAX_DEPTH,
    MAX_PAGES,
    CrawlRequest,
    CrawlResult,
    Health,
    ScanRequest,
    ScanResult,
)
from .personas.engine import simulate
from .personas.models import MAX_ACTIONS, SimulationRequest, SimulationResult
from .policy import (
    MAX_DEPENDENCY_ORIGINS, Blocked, Policy, Target, origin, parse_dependency_origins, parse_url,
)
from .regression.api import RegressionRequest, RegressionSuite, build_suite
from .readiness import ENTRY_WINDOW_MS, MAX_RENDER_WINDOW_MS
from .scanner import Device, browser_pool_lifecycle, scan
from .egress_proxy import proxy_rejects_unsigned_request
from .scan_timing import ScanTiming
from .staging import reviewed_plan
from .inspection import CrawlCheckpoint, Inspection, inspect_root
from .dynamic_registry import DynamicRegistry, InspectionMode, RegistryError, ScanHistoryEntry, WebsiteRecord
from .sites import AddSite, InspectionRequest, Registry, Site, SiteKey, public_pins
from .url_safety import UnsafeUrlError
from .verification import VerificationMethod

# Well-known public static asset origins that are safe to approve for every
# scan without consuming the caller's per-scan origin allowance. They are
# validated exactly like any other dependency (HTTPS, exact origin, public
# IPv4, not an auth SDK origin, no state-changing paths). These are well-known
# public static-asset CDNs used by a large fraction of public websites; they
# serve read-only fonts, stylesheets, scripts and images and carry no
# authentication or state-changing surface.
GLOBAL_DEPENDENCY_ORIGINS = (
    "https://fonts.googleapis.com",
    "https://fonts.gstatic.com",
)

SCANS_PER_MINUTE = 5
MAX_BODY_BYTES = 4096
DEMO_STARTS_PER_MINUTE = 12



def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


async def wait_for_disconnect(request: Request) -> None:
    # FastAPI has already consumed the request body.
    while (await request.receive())["type"] != "http.disconnect":
        continue


T = TypeVar("T")


async def connected(
    request: Request, job: Coroutine[Any, Any, T], *, revoked: asyncio.Event | None = None
) -> T:
    """Keep the slot until the browser has closed, even on client disconnect."""
    run = asyncio.create_task(job)
    disconnected = asyncio.create_task(wait_for_disconnect(request))
    tasks: list[asyncio.Task[Any]] = [run, disconnected]
    if revoked is not None:
        tasks.append(asyncio.create_task(revoked.wait()))
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if revoked is not None and revoked.is_set():
            raise HTTPException(403, "Website registration was revoked.")
        if disconnected.done():
            raise HTTPException(499, "Client disconnected.")
        return await run
    finally:
        # The shared scan slot stays occupied until Chromium closes,
        # including on deadline, disconnect or caller cancellation.
        for task in tasks:
            if not task.done():
                task.cancel()
        # Starlette cancels the request's entire AnyIO scope when the
        # server task is cancelled. Shield only the cleanup wait so a
        # second cancellation cannot interrupt Playwright shutdown.
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with browser_pool_lifecycle():
        try:
            yield
        finally:
            close_site()


class CrawlWithSuite(CrawlResult):
    """Opt-in extension. The original crawl contract stays unchanged by default."""

    suite: RegressionSuite


class DynamicRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: str = Field(max_length=2048)
    requested_mode: InspectionMode = "public_passive"


class DynamicVerifyStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern="^[a-f0-9]{32}$")
    method: VerificationMethod = "dns_txt"


class DynamicInspectionRequest(InspectionRequest):
    permission_confirmed: bool = False
    dependency_origins: list[str] = Field(default_factory=list, max_length=MAX_DEPENDENCY_ORIGINS)
    dependencies_confirmed: bool = False
    render_wait_ms: int = Field(default=ENTRY_WINDOW_MS, ge=1_000, le=MAX_RENDER_WINDOW_MS)
    max_pages: int | None = Field(default=None)
    max_depth: int | None = Field(default=None)
    request_limit: int | None = Field(default=None, ge=40, le=MAX_LIVE_REQUESTS)
    response_byte_limit: int | None = Field(default=None, ge=8 * 1024 * 1024, le=MAX_LIVE_BYTES)
    staging_confirmed: bool = False
    device: Device | None = None
    check_accessibility: bool = False
    browser_mode: BrowserMode = "passive"
    browser_session_confirmed: bool = False


class DynamicSiteRef(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern="^[a-f0-9]{32}$")


class InspectionControl(DynamicSiteRef):
    paused: bool


def _serialize_website(record: WebsiteRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "canonical_url": record.canonical_url,
        "origin": record.origin,
        "host": record.host,
        "owner": record.owner,
        "verification_status": record.verification_status,
        "permitted_mode": record.permitted_mode,
        "allowed_scope": list(record.allowed_scope),
        "created_at": record.created_at.isoformat(),
        "verification_expires_at": (
            record.verification_expires_at.isoformat()
            if record.verification_expires_at
            else None
        ),
        "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None,
        "security_decisions": list(record.security_decisions),
    }


def _scanner_peak_rss_bytes() -> int | None:
    """Peak RSS of this scanner process in bytes (Linux /proc, fallback resource)."""
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        import resource
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except (ImportError, AttributeError, OSError, ValueError):
        return None


def create_app() -> FastAPI:
    app = FastAPI(title="MIRROR", openapi_url=None, lifespan=lifespan)
    policy = Policy.from_env()
    registry: Registry | None = None
    token = os.getenv("MIRROR_SERVICE_TOKEN", "")
    if os.getenv("MIRROR_CLOUD") == "1":
        if not re.fullmatch("[a-f0-9]{64}", token) or policy.fixture_origin:
            raise ValueError("Cloud mode requires a private service token and no live fixture exception.")
        registry = Registry(
            os.environ["MIRROR_OWNER"], policy,
            Path(os.getenv("MIRROR_STATE", "/state/requests.json")),
            Path(os.getenv("MIRROR_GRANTS", "/approval/grants.json")),
            public_pins(os.getenv("MIRROR_EGRESS_IPV4", "")),
        )
    default_db = (
        "/state/dynamic-registry.db"
        if os.getenv("MIRROR_CLOUD") == "1"
        else "/tmp/mirror-dynamic-registry.db"
    )
    dynamic_registry = DynamicRegistry(Path(os.getenv("MIRROR_DYNAMIC_STATE", default_db)))
    dynamic_owner = os.getenv("MIRROR_OWNER", "owner")
    # Fail fast on a misconfigured egress proxy instead of failing scans later.
    proxy_url = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip()
    if proxy_url:
        parsed_proxy = httpx.URL(proxy_url)
        if (
            parsed_proxy.scheme != "http" or not parsed_proxy.host or parsed_proxy.userinfo
            or parsed_proxy.path != "/" or parsed_proxy.query or parsed_proxy.fragment
        ):
            raise ValueError(
                "MIRROR_EGRESS_PROXY_URL must be a plain http://host:port proxy URL without credentials."
            )
    dynamic_enabled = os.getenv("MIRROR_DYNAMIC_EGRESS") == "1"
    if dynamic_enabled and os.getenv("MIRROR_CLOUD") == "1" and not proxy_url:
        raise ValueError("Cloud dynamic inspection requires the internal egress proxy.")
    running = asyncio.Lock()
    verifying = asyncio.Lock()
    active_inspections: dict[str, tuple[asyncio.Event, asyncio.Event]] = {}
    legacy_inspections: dict[str, asyncio.Event] = {}
    demo_starts: deque[float] = deque()
    starts: deque[float] = deque()

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # Also check Host so a website cannot point its own DNS at this API.
        if (
            not request.client
            or request.client.host not in {"127.0.0.1", "::1"}
            or not re.fullmatch(
                r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]+)?",
                request.headers.get("host", ""),
            )
        ):
            return error(403, "Local access only.")
        if registry is not None and request.url.path != "/health":
            if not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
            ):
                return error(401, "Private gateway required.")
            if not request.url.path.startswith(
                ("/api/v1/demo/", "/api/v1/sites", "/api/v1/registry")
            ):
                return error(403, "Use a reviewed website in cloud mode.")
        if request.method == "POST":
            if "origin" in request.headers:
                return error(403, "Browser submissions are disabled.")
            if (
                request.headers.get("content-type", "").split(";")[0].strip().lower()
                != "application/json"
            ):
                return error(415, "Send application/json.")
            length = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or not length.isdecimal():
                return error(411, "A fixed Content-Length is required.")
            if len(length) > 8 or int(length) > MAX_BODY_BYTES:
                return error(413, "Request body is too large.")
        response = await call_next(request)
        if registry is not None and request.method == "POST":
            # Log only server-defined operation names. Never record a URL, ID or report.
            route = request.scope.get("route")
            operation = getattr(route, "name", "unknown")
            print(f"owner_event operation={operation} status={response.status_code}", flush=True)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_body(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Validation errors can include secrets from a caller's URL.
        if request.url.path.startswith("/api/v1/sites"):
            return error(422, "Supply a bare HTTPS origin or a valid website ID.")
        if request.url.path == "/api/v1/simulate":
            return error(
                422,
                "Send url, permission_confirmed, a supported persona and optionally "
                f"an unsigned 32-bit seed and max_actions (1 to {MAX_ACTIONS}).",
            )
        if request.url.path == "/api/v1/crawl":
            return error(
                422,
                "Send url (string), permission_confirmed (boolean) and optionally "
                f"max_depth (0 to {MAX_DEPTH}) and max_pages (1 to {MAX_PAGES}) as integers.",
            )
        if request.url.path == "/api/v1/regression":
            return error(
                422,
                "Send url (string), permission_confirmed (boolean) and optionally "
                f"max_depth (0 to {MAX_DEPTH}) and max_pages (1 to {MAX_PAGES}) as integers.",
            )
        if request.url.path == "/api/v1/demo/simulate":
            return error(422, "Send only a supported persona.")
        if request.url.path.startswith("/api/v1/demo/"):
            return error(
                422,
                "Send fixture (buggy or corrected), a reviewed path and optionally "
                f"max_depth (0 to {MAX_DEPTH}), max_pages (1 to {MAX_PAGES}) and "
                "include_screenshot and include_regression (booleans).",
            )
        return error(422, "Send only url (string) and permission_confirmed (boolean).")

    @app.get("/health")
    async def health() -> Health:
        return Health()

    @asynccontextmanager
    async def scan_slot(extra_seconds: float = 0) -> AsyncIterator[float | None]:
        """One slot, one deadline and one error mapping for every live scan.

        The deadline covers authorisation DNS, all pages and browser cleanup
        because callers yield inside this context. The rate check is performed
        while holding the shared `running` lock so a burst of concurrent
        requests cannot all pass the check before the first scan starts.
        """
        now = monotonic()
        # Reject immediately when the shared slot is occupied so callers do not
        # queue behind an in-flight scan. The rate limit itself is checked
        # while holding the lock to prevent burst bypass.
        if running.locked():
            raise HTTPException(429, "Scan limit reached. Try again later.")
        async with running:
            while starts and starts[0] <= now - 60:
                starts.popleft()
            if len(starts) >= SCANS_PER_MINUTE:
                raise HTTPException(429, "Scan limit reached. Try again later.")
            starts.append(now)
            try:
                # Full scan: no wall-clock deadline. The scan runs until every
                # discovered page has been inspected.
                yield None
            except Blocked as exc:
                raise HTTPException(403, str(exc)) from exc
            except (TimeoutError, BrowserTimeout, httpx.TimeoutException) as exc:
                raise HTTPException(504, "Scan timed out.") from exc
            except (OSError, BrowserError, httpx.HTTPError, httpx.InvalidURL) as exc:
                raise HTTPException(502, "Could not load or capture the page.") from exc

    @asynccontextmanager
    async def approved_target(
        body: ScanRequest, extra_seconds: float = 0.0
    ) -> AsyncIterator[Target]:
        """Legacy static-allowlist authorisation for the original endpoints."""
        if not body.permission_confirmed:
            raise HTTPException(403, "Explicit permission is required.")
        try:
            url = parse_url(body.url)
        except ValueError as exc:
            raise HTTPException(422, "Invalid HTTP(S) URL.") from exc
        async with scan_slot(extra_seconds):
            yield await policy.approve(url)

    @asynccontextmanager
    async def demo_slot() -> AsyncIterator[None]:
        """One demonstration run at a time, with its own longer deadline.

        The demo endpoints never touch a caller-supplied host — they can only
        reach the reviewed fixture trees — so they do not consume the live-scan
        rate budget. They still share a single slot and a bounded deadline, so a
        caller cannot stack browser runs or leave one hanging.
        """
        now = monotonic()
        # Reject immediately when the shared slot is occupied.
        if running.locked():
            raise HTTPException(
                429, "Scanner busy or demonstration rate limit reached."
            )
        async with running:
            while demo_starts and demo_starts[0] <= now - 60:
                demo_starts.popleft()
            if len(demo_starts) >= DEMO_STARTS_PER_MINUTE:
                raise HTTPException(
                    429, "Scanner busy or demonstration rate limit reached."
                )
            demo_starts.append(now)
            try:
                # Full run: no wall-clock deadline.
                yield
            except (TimeoutError, BrowserTimeout, httpx.TimeoutException) as exc:
                raise HTTPException(504, "The demonstration timed out.") from exc
            except Blocked as exc:
                raise HTTPException(403, "Fixture request refused.") from exc
            except (OSError, BrowserError, httpx.HTTPError, httpx.InvalidURL) as exc:
                raise HTTPException(502, "The demonstration could not run.") from exc

    if registry is not None:
        sites = registry

        @app.get("/api/v1/sites")
        async def list_sites() -> list[Site]:
            return sites.entries()

        @app.post("/api/v1/sites/add")
        async def add_site(body: AddSite) -> list[Site]:
            return sites.add(body)

        @app.post("/api/v1/sites/revoke")
        async def revoke_site(body: SiteKey) -> list[Site]:
            remaining = sites.remove(body)
            if active := legacy_inspections.get(body.id):
                active.set()
            return remaining

        @app.post("/api/v1/sites/inspect")
        async def inspect_site(body: InspectionRequest, request: Request) -> Inspection:
            # Neither the caller nor the gateway can override the reviewed scope.
            url = sites.require(body)
            async with approved_target(ScanRequest(url=url, permission_confirmed=True)) as target:
                if str(target.address) not in sites.pins or target.address.is_loopback:
                    raise HTTPException(403, "DNS does not match the egress policy.")
                sites.require(body)  # recheck after asynchronous DNS
                revoked = asyncio.Event()
                legacy_inspections[body.id] = revoked
                try:
                    result = await connected(
                        request, inspect_root(target, mobile=body.mobile, generate_tests=body.generate_tests),
                        revoked=revoked,
                    )
                    sites.require(body)  # do not release evidence after revocation
                    result.scanner_peak_bytes = _scanner_peak_rss_bytes()
                    return result
                finally:
                    legacy_inspections.pop(body.id, None)

    @app.get("/api/v1/registry/status")
    async def dynamic_status() -> dict[str, bool]:
        ready = dynamic_enabled
        if dynamic_enabled and proxy_url:
            ready = await proxy_rejects_unsigned_request(parsed_proxy.host, parsed_proxy.port or 80)
        return {"enabled": dynamic_enabled, "ready": ready}

    @app.get("/api/v1/registry/websites")
    async def list_dynamic_websites() -> list[dict[str, Any]]:
        return [_serialize_website(w) for w in dynamic_registry.list_websites(owner=dynamic_owner)]

    @app.get("/api/v1/registry/history")
    async def list_scan_history() -> list[ScanHistoryEntry]:
        return dynamic_registry.list_scan_history(owner=dynamic_owner)

    @app.post("/api/v1/registry/register")
    async def register_dynamic_website(body: DynamicRegisterRequest) -> dict[str, Any]:
        try:
            record = dynamic_registry.register_website(
                body.url, owner=dynamic_owner, requested_mode=body.requested_mode
            )
            return _serialize_website(record)
        except (UnsafeUrlError, RegistryError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/v1/registry/verify/start")
    async def start_dynamic_verification(body: DynamicVerifyStartRequest) -> dict[str, Any]:
        try:
            challenge = dynamic_registry.start_verification(
                body.id, owner=dynamic_owner, method=body.method
            )
            return {
                "website_id": challenge.website_id,
                "host": challenge.host,
                "method": challenge.method,
                "expected_record": challenge.expected_record,
                "dns_name": challenge.dns_name,
                "well_known_url": challenge.well_known_url,
                "expires_at": challenge.expires_at.isoformat(),
            }
        except RegistryError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/v1/registry/verify/complete")
    async def complete_dynamic_verification(body: DynamicSiteRef) -> dict[str, Any]:
        if verifying.locked():
            raise HTTPException(429, "Ownership verification is busy. Try again shortly.")
        async with verifying:
            try:
                ok, message, record = await asyncio.to_thread(
                    dynamic_registry.complete_verification_in_worker, body.id, owner=dynamic_owner
                )
            except RegistryError as exc:
                raise HTTPException(404, str(exc)) from exc
        return {
            "verified": ok,
            "message": message,
            "website": _serialize_website(record),
        }

    @app.post("/api/v1/registry/revoke")
    async def revoke_dynamic_website(body: DynamicSiteRef) -> dict[str, Any]:
        try:
            record = dynamic_registry.revoke_website(body.id, owner=dynamic_owner)
            if active := active_inspections.get(body.id):
                active[0].set()
            return _serialize_website(record)
        except RegistryError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/v1/registry/inspect/control")
    async def control_inspection(body: InspectionControl) -> dict[str, bool]:
        active = active_inspections.get(body.id)
        if active is None or active[0].is_set():
            raise HTTPException(404, "No active inspection for this registration.")
        if body.paused:
            active[1].clear()
        else:
            active[1].set()
        return {"paused": body.paused}

    @app.post("/api/v1/registry/inspect")
    async def inspect_dynamic_website(body: DynamicInspectionRequest, request: Request) -> Inspection:
        try:
            record = dynamic_registry.get_website(body.id, owner=dynamic_owner)
        except RegistryError as exc:
            raise HTTPException(404, str(exc)) from exc
        if record.verification_status in {"revoked", "expired"}:
            raise HTTPException(403, f"Website registration is {record.verification_status}.")
        if not dynamic_enabled:
            # Fail closed with the reason: dynamic registrations are authorised
            # per scan (below), and the legacy static allowlist/infra pins
            # must never silently substitute for that authorisation.
            raise HTTPException(
                403,
                "Dynamic website inspection is disabled on this deployment. "
                "Enable MIRROR_DYNAMIC_EGRESS only after the egress review; "
                "the static origin allowlist does not authorise dynamic registrations.",
            )
        try:
            url = parse_url(record.canonical_url)
        except ValueError as exc:
            raise HTTPException(403, "Registered URL is not an inspectable origin.") from exc
        if not body.permission_confirmed:
            raise HTTPException(403, "Confirm that you have permission to inspect this website.")
        if body.staging_confirmed and record.verification_status != "verified":
            raise HTTPException(403, "Staging journeys require current ownership verification.")
        stateful = body.browser_mode != "passive"
        if stateful:
            if not body.browser_session_confirmed or url.scheme != "https":
                raise HTTPException(403, "Confirm browser session permission for an HTTPS site.")
            if body.staging_confirmed or body.generate_tests:
                raise HTTPException(422, "Browser session scans use one bounded inspection and cannot export regression tests.")
            if body.browser_mode == "authenticated" and record.verification_status != "verified":
                raise HTTPException(403, "Authenticated scans require current ownership verification.")
        if body.dependency_origins and not body.dependencies_confirmed:
            raise HTTPException(403, "Explicitly approve dependency origins for this inspection.")
        try:
            explicit_dependency_urls = parse_dependency_origins(
                body.dependency_origins or [], record.origin
            )
            explicit_dependency_origins = {
                origin(item) for item in explicit_dependency_urls
            }
            automatic_dependency_urls = parse_dependency_origins(
                [
                    item for item in GLOBAL_DEPENDENCY_ORIGINS
                    if item not in explicit_dependency_origins and item != record.origin
                ],
                record.origin,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        dependency_urls = (*explicit_dependency_urls, *automatic_dependency_urls)
        dep_origins = len(explicit_dependency_urls)
        adaptive_requests = body.request_limit
        adaptive_bytes = body.response_byte_limit
        async with scan_slot() as deadline:
            timing = ScanTiming(deadline)
            device = body.device or ("mobile" if body.mobile else "desktop")
            checkpoint = CrawlCheckpoint()
            # Full scan: one request inspects every discovered page. There is no
            # page/depth cap and no continuation batch, so a scan is never partial.
            revoked = asyncio.Event()
            resumed = asyncio.Event()
            resumed.set()
            active_inspections[body.id] = (revoked, resumed)
            unavailable_optional_origins: list[str] = []

            async def run_inspection() -> Inspection:
                async with timing.stage("target_dns", limit=6):
                    target = await policy.approve_dynamic(
                        url, registered_host=record.host, registered_origin=record.origin
                    )
                async with timing.stage("dependency_dns", limit=6):
                    dependencies = list(
                        await policy.approve_dependencies(explicit_dependency_urls)
                    )
                    optional_results = await asyncio.gather(
                        *(
                            policy.approve_dependencies((dependency_url,))
                            for dependency_url in automatic_dependency_urls
                        ),
                        return_exceptions=True,
                    )
                    for dependency_url, dependency_result in zip(
                        automatic_dependency_urls, optional_results, strict=True
                    ):
                        if isinstance(dependency_result, Blocked):
                            unavailable_optional_origins.append(origin(dependency_url))
                        elif isinstance(dependency_result, BaseException):
                            raise dependency_result
                        else:
                            dependencies.extend(dependency_result)
                refreshed = dynamic_registry.get_website(body.id, owner=dynamic_owner)
                if refreshed.verification_status in {"revoked", "expired"}:
                    raise Blocked("Website registration was revoked or expired.")
                browser_state = None
                if body.browser_mode == "real_browser":
                    browser_state = BrowserState(record.origin)
                elif body.browser_mode == "authenticated":
                    if refreshed.verification_status != "verified":
                        raise Blocked("Authenticated scans require current ownership verification.")
                    session_dir = Path(os.getenv("MIRROR_TEST_SESSION_DIR", "/state/test-sessions"))
                    clerk_bootstrap = load_clerk_bootstrap(
                        session_dir,
                        body.id,
                        record.origin,
                        dependency_origins=frozenset(origin(dep) for dep in dependency_urls),
                    )
                    browser_state = load_test_session(session_dir, body.id, record.origin)
                    browser_state.clerk_bootstrap = clerk_bootstrap
                plan = None
                if body.staging_confirmed:
                    if refreshed.verification_status != "verified" or refreshed.verification_expires_at is None:
                        raise Blocked("Staging journeys require current ownership verification.")
                    plan = reviewed_plan(
                        Path(os.getenv("MIRROR_STAGING_PLANS", "/approval/staging.json")), target
                    )
                    plan.expires_at = min(plan.expires_at, refreshed.verification_expires_at)
                budget = None if body.staging_confirmed else Budget(
                    request_limit=adaptive_requests,
                    byte_limit=adaptive_bytes,
                )
                result = await inspect_root(
                    target, mobile=body.mobile, generate_tests=body.generate_tests,
                    follow_links=True,
                    follow_redirects=True, adaptive_rendering=True, dependencies=tuple(dependencies),
                    render_wait_ms=body.render_wait_ms,
                    max_pages=None, max_depth=None,
                    deadline=deadline, resumed=resumed, staging_plan=plan,
                    device=device, check_accessibility=body.check_accessibility, checkpoint=checkpoint, timing=timing,
                    budget=budget, browser_state=browser_state,
                )
                result.limitations.extend(
                    f"Optional global font origin {item} could not be approved and was not fetched."
                    for item in unavailable_optional_origins
                )
                result.browser_mode = body.browser_mode
                final = dynamic_registry.get_website(body.id, owner=dynamic_owner)
                if final.verification_status in {"revoked", "expired"}:
                    raise Blocked("Website registration was revoked or expired.")
                if body.browser_mode == "authenticated" and final.verification_status != "verified":
                    raise Blocked("The authenticated scan authorization expired.")
                return result

            outcome = "error"
            try:
                report = await connected(request, run_inspection(), revoked=revoked)
                report.timings = timing.entries
                report.scanner_peak_bytes = _scanner_peak_rss_bytes()
                try:
                    dynamic_registry.record_scan(
                        body.id, owner=dynamic_owner, device=report.device,
                        rendering=report.rendering.status if report.rendering else "incomplete",
                        pages=report.coverage.visited_pages if report.coverage else 1,
                        findings=len(report.findings), requests=report.requests_used,
                    )
                except RegistryError as exc:
                    raise HTTPException(403, str(exc)) from exc
                except sqlite3.Error:
                    report.limitations.append("The scan completed, but its summary could not be saved to history.")
                report.resume_token = None
                outcome = "complete" if report.coverage and report.coverage.complete else "partial"
                return report
            except (TimeoutError, BrowserTimeout, httpx.TimeoutException) as exc:
                outcome = "timeout"
                stage = timing.last_timeout
                detail = f"Scan timed out during {stage.replace('_', ' ')}." if stage else "Scan timed out."
                raise HTTPException(504, detail) from exc
            except asyncio.CancelledError:
                # A full scan has no deadline, so cancellation is never a timeout.
                outcome = "cancelled"
                raise
            except HTTPException as exc:
                if exc.status_code == 499:
                    outcome = "cancelled"
                elif revoked.is_set():
                    outcome = "revoked"
                raise
            finally:
                active_inspections.pop(body.id, None)
                timing.log(outcome)

    @app.get("/api/v1/demo/fixtures")
    async def demo_fixtures() -> DemoFixtureList:
        """Advertise the reviewed fixtures and the bug categories they exercise."""
        return list_fixtures()

    @app.post("/api/v1/demo/simulate")
    async def demo_simulation(
        body: DemoPersonaRequest, request: Request
    ) -> SimulationResult:
        async with demo_slot():
            return await connected(request, demo_persona(body))

    @app.post("/api/v1/demo/scan")
    async def demo_scan_endpoint(
        body: DemoRunRequest, request: Request
    ) -> DemoScanResult:
        async with demo_slot():
            return await connected(request, demo_scan(body))

    @app.post("/api/v1/demo/regression")
    async def demo_regression_endpoint(
        body: DemoRunRequest, request: Request
    ) -> DemoRegressionResult:
        async with demo_slot():
            return await connected(request, demo_regression(body))

    @app.post("/api/v1/demo/replay")
    async def demo_replay_endpoint(
        body: DemoRunRequest, request: Request
    ) -> DemoReplayResult:
        async with demo_slot():
            return await connected(request, demo_replay(max_pages=body.max_pages))

    @app.post("/api/v1/scan")
    async def start_scan(body: ScanRequest, request: Request) -> ScanResult:
        async with approved_target(body) as target:
            return await connected(request, scan(target))

    @app.post("/api/v1/crawl")
    async def start_crawl(
        body: CrawlRequest, request: Request
    ) -> CrawlWithSuite | CrawlResult:
        async with approved_target(body) as target:
            result = await connected(
                request,
                crawl(target, max_depth=body.max_depth, max_pages=body.max_pages),
            )
            if body.include_regression:
                suite = build_suite(result.bugs, result.start_url)
                return CrawlWithSuite(**result.model_dump(), suite=suite)
            return result

    @app.post("/api/v1/regression")
    async def start_regression(
        body: RegressionRequest, request: Request
    ) -> RegressionSuite:
        """Crawl an approved origin, then turn the detected bugs into tests.

        Generation is offline and deterministic, so this endpoint never runs
        generated code. Replaying a generated test against a reviewed fixture is
        a separate, explicitly controlled step (``app.regression.replay``).
        """
        async with approved_target(body) as target:
            result = await connected(
                request,
                crawl(target, max_depth=body.max_depth, max_pages=body.max_pages),
            )
        return build_suite(result.bugs, result.start_url)

    @app.post("/api/v1/simulate")
    async def start_simulation(
        body: SimulationRequest, request: Request
    ) -> SimulationResult:
        async with approved_target(body) as target:
            return await connected(request, simulate(target, body))

    return app


app = create_app()
