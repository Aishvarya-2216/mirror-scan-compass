"""Focused regression tests for production benchmark #14 compatibility fixes.

Covers:
1. Scoped, single-use Clerk Development bootstrap (opt-in only; passive POST stays blocked).
2. ExpenseAI early stop when Clerk initialization is definitively blocked (no 12s timeout).
3. SplitSetGo bounded RemoteProtocolError recovery with Connection: close and realistic timeout.
4. SenTinal per-source media sampling so one video cannot starve another under fixed limits.
5. Faster settling on HTTP >= 400 fallback documents while keeping 200 script observation intact.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread
from time import monotonic

import httpx
import pytest
from pydantic import ValidationError

from app.browser_state import BrowserState
from app.clerk_bootstrap import AuthorizedClerkBootstrap, ClerkBootstrapState
from app.network import (
    MAX_ASSET_RETRIES,
    MAX_MEDIA_CHUNKS,
    MAX_MEDIA_CHUNKS_PER_SOURCE,
    MAX_RETRIES_PER_ASSET,
    Budget,
    DependencyClient,
    Network,
    ResourceRefusal,
    classify_http_status,
)
from app.policy import Blocked, Target
from app.readiness import observe_rendering
from app.scanner import browser_session, open_page


def _authorized_config(**overrides) -> AuthorizedClerkBootstrap:
    base = {
        "enabled": True,
        "registered_site_origin": "https://qa.example",
        "isolated_frontend_api_origin": "https://disposable.clerk.accounts.dev",
        "method": "POST",
        "path": "/v1/dev_browser",
        "request_body": "empty",
        "max_invocations_per_scan": 1,
        "redirects": False,
        "retries": False,
        "authorization_expires_at": datetime.now(timezone.utc) + timedelta(minutes=20),
        "allowed_followup_get_paths": ["/v1/client"],
    }
    return AuthorizedClerkBootstrap.model_validate({**base, **overrides})


# --------------------------------------------------------------------------- #
# 1. Clerk scoped bootstrap (never global POST, never weakens passive mode)
# --------------------------------------------------------------------------- #


def test_authorized_clerk_config_rejects_broad_or_expired_scopes():
    assert _authorized_config().enabled is True
    for bad in (
        {"enabled": False},
        {"isolated_frontend_api_origin": "https://clerk.production.example"},
        {"isolated_frontend_api_origin": "https://*.clerk.accounts.dev"},
        {"registered_site_origin": "http://qa.example"},
        {"authorization_expires_at": datetime.now(timezone.utc) + timedelta(hours=2)},
        {"authorization_expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)},
        {"allowed_followup_get_paths": ["/v1/dev_browser"]},
        {"allowed_followup_get_paths": ["/v1/../secret"]},
        {"allowed_followup_get_paths": ["/admin"]},
    ):
        with pytest.raises(ValidationError):
            _authorized_config(**bad)


@pytest.mark.anyio
async def test_clerk_bootstrap_allows_one_scoped_call_and_exact_followup_get():
    app_target = Target(httpx.URL("https://qa.example/"), IPv4Address("192.0.0.10"))
    clerk_target = Target(httpx.URL("https://disposable.clerk.accounts.dev/"), IPv4Address("192.0.0.11"))
    calls: list[tuple[str, str]] = []
    jwt = "db_jwt_synthetic_token_123"

    async def respond(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.method == "POST" and request.url.path == "/v1/dev_browser":
            assert request.headers.get("content-length") == "0"
            assert request.headers.get("connection") == "close"
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "access-control-allow-origin": "https://qa.example",
                    "clerk-db-jwt": jwt,
                },
                stream=httpx.ByteStream(json.dumps({"id": jwt}).encode()),
            )
        if request.method == "GET" and request.url.path == "/v1/client":
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "access-control-allow-origin": "https://qa.example",
                },
                stream=httpx.ByteStream(json.dumps({"signed_in": False}).encode()),
            )
        pytest.fail(f"Unexpected request reached transport: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        deps = {"https://disposable.clerk.accounts.dev": DependencyClient(clerk_target, client, True)}
        budget = Budget(request_limit=40)
        state = BrowserState("https://qa.example", clerk_bootstrap=ClerkBootstrapState(_authorized_config()))
        net = Network(app_target, client, budget, via_proxy=True, dependencies=deps, browser_state=state)

        # Non-empty body rejected
        with pytest.raises(ResourceRefusal) as err:
            await net.fetch(
                "POST",
                "https://disposable.clerk.accounts.dev/v1/dev_browser",
                resource_type="fetch",
                request_origin="https://qa.example",
                body_empty=False,
            )
        assert err.value.kind == "non_passive_method"
        assert calls == []

        # Single authorized bodyless POST succeeds
        status, headers, _ = await net.fetch(
            "POST",
            "https://disposable.clerk.accounts.dev/v1/dev_browser",
            resource_type="fetch",
            request_origin="https://qa.example",
            body_empty=True,
        )
        assert status == 200
        assert headers["cache-control"] == "no-store"
        assert state.clerk_bootstrap is not None and state.clerk_bootstrap.has_token

        # Replay of POST is blocked
        with pytest.raises(ResourceRefusal):
            await net.fetch(
                "POST",
                "https://disposable.clerk.accounts.dev/v1/dev_browser",
                resource_type="fetch",
                request_origin="https://qa.example",
                body_empty=True,
            )

        # Arbitrary POST to /v1/sessions is blocked
        with pytest.raises(ResourceRefusal):
            await net.fetch(
                "POST",
                "https://disposable.clerk.accounts.dev/v1/sessions",
                resource_type="fetch",
                request_origin="https://qa.example",
                body_empty=True,
            )

        # Exact follow-up GET with matching token succeeds
        status, _, _ = await net.fetch(
            "GET",
            f"https://disposable.clerk.accounts.dev/v1/client?__clerk_db_jwt={jwt}",
            resource_type="fetch",
            request_origin="https://qa.example",
        )
        assert status == 200

        # Mismatched token is rejected
        with pytest.raises(Blocked):
            await net.fetch(
                "GET",
                "https://disposable.clerk.accounts.dev/v1/client?__clerk_db_jwt=wrong_token",
                resource_type="fetch",
                request_origin="https://qa.example",
            )

        # Unlisted GET path is rejected
        with pytest.raises(Blocked):
            await net.fetch(
                "GET",
                f"https://disposable.clerk.accounts.dev/v1/me?__clerk_db_jwt={jwt}",
                resource_type="fetch",
                request_origin="https://qa.example",
            )

        assert len(calls) == 2
        assert budget.requests == 2


@pytest.mark.anyio
async def test_passive_mode_still_blocks_clerk_bootstrap_and_records_block_time():
    app_target = Target(httpx.URL("https://expense.example/"), IPv4Address("192.0.0.10"))
    clerk_target = Target(httpx.URL("https://comic-snipe-29.clerk.accounts.dev/"), IPv4Address("192.0.0.11"))

    async def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"Passive scan dispatched {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as client:
        deps = {"https://comic-snipe-29.clerk.accounts.dev": DependencyClient(clerk_target, client, True)}
        net = Network(app_target, client, Budget(request_limit=40), via_proxy=True, dependencies=deps)
        with pytest.raises(ResourceRefusal, match="Clerk development-browser identity"):
            await net.fetch(
                "POST",
                "https://comic-snipe-29.clerk.accounts.dev/v1/dev_browser",
                resource_type="xhr",
                request_origin="https://expense.example",
            )
        assert net.auth_dependency_blocked_at is not None
        assert net.auth_dependency_blocked_reason is not None


# --------------------------------------------------------------------------- #
# 2. ExpenseAI: early exit on blocked auth dependency (no 12s timeout)
# --------------------------------------------------------------------------- #


@pytest.mark.anyio
async def test_observe_rendering_stops_early_when_auth_dependency_blocked():
    class SpinnerSite(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>ExpenseAI</title>"
                b"<main aria-busy='true'><div class='spinner'>Loading...</div></main></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SpinnerSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="domcontentloaded")
            net.auth_dependency_blocked_at = monotonic()
            net.auth_dependency_blocked_reason = "Clerk bootstrap blocked"
            rendering = await observe_rendering(page, net, 12_000)
            assert rendering.timed_out is False
            assert rendering.status == "incomplete"
            assert rendering.disposition == "policy_restricted"
            assert rendering.waited_ms < 5_000
            assert any("authentication initialization" in r.lower() for r in rendering.reasons)
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


# --------------------------------------------------------------------------- #
# 3. SplitSetGo: bounded RemoteProtocolError recovery with Connection: close
# --------------------------------------------------------------------------- #


@pytest.mark.anyio
async def test_remote_protocol_error_recovers_within_bounded_retries():
    attempts: list[str | None] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(request.headers.get("connection"))
        if len(attempts) <= 2:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        return httpx.Response(
            200,
            headers={"content-type": "text/javascript"},
            stream=httpx.ByteStream(b"// clerk bundle"),
        )

    target = Target(httpx.URL("https://splitsetgo.example/"), IPv4Address("192.0.0.10"))
    clerk = Target(httpx.URL("https://neutral-caiman-24.clerk.accounts.dev/"), IPv4Address("192.0.0.11"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        budget = Budget(request_limit=40)
        deps = {"https://neutral-caiman-24.clerk.accounts.dev": DependencyClient(clerk, client, True)}
        net = Network(target, client, budget, via_proxy=True, dependencies=deps, observe_dependencies=True)
        url = "https://neutral-caiman-24.clerk.accounts.dev/npm/@clerk/clerk-js@5.128.3/dist/clerk.browser.js"
        status, _, body = await net.fetch_browser_asset("GET", url, resource_type="script")
        assert status == 200 and body == b"// clerk bundle"
        assert attempts[0] != "close"
        assert attempts[1:] == ["close", "close"]
        assert budget.asset_retries == 2 <= MAX_ASSET_RETRIES
        assert budget.asset_retries == MAX_RETRIES_PER_ASSET
        assert budget.asset_recoveries == 1
        assert budget.requests == 3


# --------------------------------------------------------------------------- #
# 4. SenTinal: per-source media sampling prevents one video starving another
# --------------------------------------------------------------------------- #


@pytest.mark.anyio
async def test_per_source_media_sampling_prevents_video_starvation():
    chunk = b"0" * 16

    async def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206,
            headers={"content-type": "video/mp4", "content-range": "bytes 0-15/1000000"},
            stream=httpx.ByteStream(chunk),
        )

    target = Target(httpx.URL("https://sentinal.example/"), IPv4Address("192.0.0.10"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        net = Network(target, client, Budget(request_limit=40, byte_limit=8 * 1024 * 1024))
        for _ in range(MAX_MEDIA_CHUNKS_PER_SOURCE):
            status, _, _ = await net.fetch("GET", "https://sentinal.example/main.mp4", resource_type="media", media_range="bytes=0-15")
            assert status == 206
        # First video hits its per-source cap before exhausting the page-wide cap.
        with pytest.raises(ResourceRefusal, match="bounded media sample limit"):
            await net.fetch("GET", "https://sentinal.example/main.mp4", resource_type="media", media_range="bytes=0-15")
        # Second video can still be sampled cleanly!
        for _ in range(MAX_MEDIA_CHUNKS_PER_SOURCE):
            status, _, _ = await net.fetch("GET", "https://sentinal.example/hero.mp4", resource_type="media", media_range="bytes=0-15")
            assert status == 206
        assert net.media_chunks == MAX_MEDIA_CHUNKS == 2 * MAX_MEDIA_CHUNKS_PER_SOURCE
        with pytest.raises(ResourceRefusal, match="bounded media sample limit"):
            await net.fetch("GET", "https://sentinal.example/third.mp4", resource_type="media", media_range="bytes=0-15")


# --------------------------------------------------------------------------- #
# 5. Performance: HTTP >= 400 fallback avoids unnecessary 2.8s script floor
# --------------------------------------------------------------------------- #


@pytest.mark.anyio
async def test_http_404_script_page_settles_without_extra_regression_floor():
    class NotFoundSite(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>Not Found</title>"
                b"<main><h1>Page not found</h1><p>Fallback rendered.</p></main>"
                b"<script>window.ok = true;</script></html>"
            )
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), NotFoundSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            rendering = await observe_rendering(page, net, 12_000, status_code=404)
            assert rendering.status == "settled"
            assert rendering.timed_out is False
            assert rendering.waited_ms < 2_200
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_clerk_bootstrap_rejects_redirect_and_non_json_responses():
    app_target = Target(httpx.URL("https://qa.example/"), IPv4Address("192.0.0.10"))
    clerk_target = Target(httpx.URL("https://disposable.clerk.accounts.dev/"), IPv4Address("192.0.0.11"))

    async def redirect_respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://other.example/steal"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(redirect_respond)) as client:
        deps = {"https://disposable.clerk.accounts.dev": DependencyClient(clerk_target, client, True)}
        state = BrowserState("https://qa.example", clerk_bootstrap=ClerkBootstrapState(_authorized_config()))
        net = Network(app_target, client, Budget(request_limit=40), via_proxy=True, dependencies=deps, browser_state=state)
        with pytest.raises(Blocked, match="redirects are disabled"):
            await net.fetch(
                "POST",
                "https://disposable.clerk.accounts.dev/v1/dev_browser",
                resource_type="fetch",
                request_origin="https://qa.example",
                body_empty=True,
            )

    async def html_respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            stream=httpx.ByteStream(b"<html>not json</html>"),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(html_respond)) as client:
        deps = {"https://disposable.clerk.accounts.dev": DependencyClient(clerk_target, client, True)}
        state = BrowserState("https://qa.example", clerk_bootstrap=ClerkBootstrapState(_authorized_config()))
        net = Network(app_target, client, Budget(request_limit=40), via_proxy=True, dependencies=deps, browser_state=state)
        with pytest.raises(Blocked, match="did not return JSON"):
            await net.fetch(
                "POST",
                "https://disposable.clerk.accounts.dev/v1/dev_browser",
                resource_type="fetch",
                request_origin="https://qa.example",
                body_empty=True,
            )
        assert state.clerk_bootstrap is not None and not state.clerk_bootstrap.has_token


@pytest.mark.anyio
async def test_observe_rendering_partial_visible_content_when_auth_blocked():
    class VisibleSite(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>SplitSetGo</title>"
                b"<main><h1>Split expenses effortlessly</h1><p>Public landing rendered.</p></main>"
                b"<script>window.ok = true;</script></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), VisibleSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            net.auth_dependency_blocked_at = monotonic()
            net.auth_dependency_blocked_reason = "Clerk bootstrap blocked"
            rendering = await observe_rendering(page, net, 12_000)
            assert rendering.timed_out is False
            assert rendering.status == "partial"
            assert rendering.disposition == "policy_restricted"
            assert rendering.content_visible is True
            assert rendering.waited_ms < 2_500
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_invalid_media_html_vs_scanner_chunk_limit_are_distinct():
    async def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/hero-video.webm":
            return httpx.Response(200, headers={"content-type": "text/html"}, stream=httpx.ByteStream(b"<html>fallback</html>"))
        return httpx.Response(
            206,
            headers={"content-type": "video/mp4", "content-range": "bytes 0-15/100000"},
            stream=httpx.ByteStream(b"x" * 16),
        )

    target = Target(httpx.URL("https://splitsetgo.example/"), IPv4Address("192.0.0.10"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        net = Network(target, client, Budget(request_limit=40, byte_limit=8 * 1024 * 1024))
        with pytest.raises(ResourceRefusal) as bad_mime:
            await net.fetch("GET", "https://splitsetgo.example/hero-video.webm", resource_type="media", media_range="bytes=0-15")
        assert bad_mime.value.kind == "target_defect"
        for _ in range(MAX_MEDIA_CHUNKS_PER_SOURCE):
            status, _, _ = await net.fetch("GET", "https://splitsetgo.example/hero.mp4", resource_type="media", media_range="bytes=0-15")
            assert status == 206
        with pytest.raises(ResourceRefusal) as chunk_cap:
            await net.fetch("GET", "https://splitsetgo.example/hero.mp4", resource_type="media", media_range="bytes=0-15")
        assert chunk_cap.value.kind == "scanner_limit"


@pytest.mark.parametrize(
    "status,expected",
    [(403, "target_access_restricted"), (401, "target_access_restricted"), (429, "target_access_restricted"),
     (502, "target_defect"), (503, "target_defect"), (504, "target_defect"), (404, "target_defect")],
)
def test_classify_http_status_target_side(status: int, expected: str):
    assert classify_http_status(status) == expected
