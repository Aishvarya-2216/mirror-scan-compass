"""Local-only FastAPI entry point. Run one worker so limits are shared."""

import asyncio
import re
from collections import deque
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from time import monotonic
from typing import Any, TypeVar

import httpx
from anyio import CancelScope
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout
from starlette.middleware.base import RequestResponseEndpoint

from .crawler import crawl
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
from .policy import Blocked, Policy, Target, parse_url
from .regression.api import RegressionRequest, RegressionSuite, build_suite
from .scanner import scan

SCAN_TIMEOUT_SECONDS = 15
SCANS_PER_MINUTE = 5
MAX_BODY_BYTES = 4096
DEMO_STARTS_PER_MINUTE = 12
#: A demonstration replay drives several real browser runs over the reviewed
#: fixtures, so it needs a longer deadline than a single live scan.
DEMO_TIMEOUT_SECONDS = 180


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


async def wait_for_disconnect(request: Request) -> None:
    # FastAPI has already consumed the request body.
    while (await request.receive())["type"] != "http.disconnect":
        continue


T = TypeVar("T")


async def connected(request: Request, job: Coroutine[Any, Any, T]) -> T:
    """Keep the slot until the browser has closed, even on client disconnect."""
    run = asyncio.create_task(job)
    disconnected = asyncio.create_task(wait_for_disconnect(request))
    try:
        await asyncio.wait((run, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if disconnected.done():
            raise HTTPException(499, "Client disconnected.")
        return await run
    finally:
        # The shared scan slot stays occupied until Chromium closes,
        # including on deadline, disconnect or caller cancellation.
        for task in (run, disconnected):
            if not task.done():
                task.cancel()
        # Starlette cancels the request's entire AnyIO scope when the
        # server task is cancelled. Shield only the cleanup wait so a
        # second cancellation cannot interrupt Playwright shutdown.
        with CancelScope(shield=True):
            await asyncio.gather(run, disconnected, return_exceptions=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        close_site()


class CrawlWithSuite(CrawlResult):
    """Opt-in extension. The original crawl contract stays unchanged by default."""

    suite: RegressionSuite


def create_app() -> FastAPI:
    app = FastAPI(title="MIRROR", openapi_url=None, lifespan=lifespan)
    policy = Policy.from_env()
    running = asyncio.Lock()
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
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_body(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Validation errors can include secrets from a caller's URL.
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
    async def approved_target(body: ScanRequest) -> AsyncIterator[Target]:
        """One slot and one deadline cover DNS, all pages and browser cleanup."""
        if not body.permission_confirmed:
            raise HTTPException(403, "Explicit permission is required.")
        try:
            url = parse_url(body.url)
        except ValueError as exc:
            raise HTTPException(422, "Invalid HTTP(S) URL.") from exc

        now = monotonic()
        while starts and starts[0] <= now - 60:
            starts.popleft()
        if running.locked() or len(starts) >= SCANS_PER_MINUTE:
            raise HTTPException(429, "Scan limit reached. Try again later.")

        async with running:
            starts.append(now)
            try:
                async with asyncio.timeout(SCAN_TIMEOUT_SECONDS):
                    yield await policy.approve(url)
            except Blocked as exc:
                raise HTTPException(403, str(exc)) from exc
            except (TimeoutError, BrowserTimeout, httpx.TimeoutException) as exc:
                raise HTTPException(504, "Scan timed out.") from exc
            except (OSError, BrowserError, httpx.HTTPError, httpx.InvalidURL) as exc:
                raise HTTPException(502, "Could not load or capture the page.") from exc

    @asynccontextmanager
    async def demo_slot() -> AsyncIterator[None]:
        """One demonstration run at a time, with its own longer deadline.

        The demo endpoints never touch a caller-supplied host — they can only
        reach the reviewed fixture trees — so they do not consume the live-scan
        rate budget. They still share a single slot and a bounded deadline, so a
        caller cannot stack browser runs or leave one hanging.
        """
        now = monotonic()
        while demo_starts and demo_starts[0] <= now - 60:
            demo_starts.popleft()
        if running.locked() or len(demo_starts) >= DEMO_STARTS_PER_MINUTE:
            raise HTTPException(
                429, "Scanner busy or demonstration rate limit reached."
            )
        async with running:
            demo_starts.append(now)
            try:
                async with asyncio.timeout(DEMO_TIMEOUT_SECONDS):
                    yield
            except (TimeoutError, BrowserTimeout, httpx.TimeoutException) as exc:
                raise HTTPException(504, "The demonstration timed out.") from exc
            except Blocked as exc:
                raise HTTPException(403, "Fixture request refused.") from exc
            except (OSError, BrowserError, httpx.HTTPError, httpx.InvalidURL) as exc:
                raise HTTPException(502, "The demonstration could not run.") from exc

    @app.get("/api/v1/demo/fixtures")
    async def demo_fixtures() -> DemoFixtureList:
        """Advertise the reviewed fixtures and the bug categories they exercise."""
        return list_fixtures()

    @app.post("/api/v1/demo/simulate")
    async def demo_simulation(
        body: DemoPersonaRequest, request: Request
    ) -> SimulationResult:
        async with demo_slot():
            async with asyncio.timeout(SCAN_TIMEOUT_SECONDS):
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
