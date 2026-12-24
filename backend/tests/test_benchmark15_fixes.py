"""Regression tests for production benchmark #15 (run 51264910799, commit e961057) root causes.

Covers:
1. Clerk JS 5.128.3 version query params on POST /v1/dev_browser (still rejecting unknown params/tokens).
2. SenTinal advancing splash progress (32% -> 100%) is NOT aborted prematurely by auth_blocked_early_stop.
3. SplitSetGo /dashboard invisible black-on-black / unpainted (no FCP) page never falsely sets content_visible=True.
4. Expand Testing persistent Socket.IO polling does not hang readiness for 12 seconds; POST stays blocked.
5. LambdaTest unapproved critical stylesheet/script refusal stops early instead of timing out at 12 seconds.
6. Proxy saturation responds with HTTP 503 instead of silently closing the TCP socket (RemoteProtocolError).
7. Child routes with completed load & quiet content settle without repeating the 2.8s entry script floor.
8. Release-gate evaluator reports exact failed metrics, affected websites, and refusal causes.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread
from time import monotonic

import httpx
import pytest

from app import egress_proxy
from app.browser_state import BrowserState
from app.clerk_bootstrap import AuthorizedClerkBootstrap, ClerkBootstrapState
from app.network import Budget, DependencyClient, Network, is_persistent_transport
from app.policy import Target
from app.readiness import observe_rendering
from app.scanner import browser_session, open_page

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy" / "benchmark"))
from score_live import explain_gate_failures, format_gate_report, release_gates, score


def _clerk_state() -> ClerkBootstrapState:
    return ClerkBootstrapState(
        AuthorizedClerkBootstrap.model_validate({
            "enabled": True,
            "registered_site_origin": "https://qa.example",
            "isolated_frontend_api_origin": "https://disposable.clerk.accounts.dev",
            "authorization_expires_at": datetime.now(timezone.utc) + timedelta(minutes=20),
            "allowed_followup_get_paths": ["/v1/client"],
        })
    )


def test_clerk_bootstrap_accepts_only_version_query_params():
    state = _clerk_state()
    base = "https://disposable.clerk.accounts.dev/v1/dev_browser"
    assert state.can_bootstrap(
        initiating_origin="https://qa.example",
        method="POST",
        raw_url=f"{base}?__clerk_api_version=2025-11-10&_clerk_js_version=5.128.3",
        body_empty=True,
    )
    assert not state.can_bootstrap(
        initiating_origin="https://qa.example",
        method="POST",
        raw_url=f"{base}?__clerk_db_jwt=injected",
        body_empty=True,
    )
    assert not state.can_bootstrap(
        initiating_origin="https://qa.example",
        method="POST",
        raw_url=f"{base}?_clerk_js_version=5.128.3&_clerk_js_version=evil",
        body_empty=True,
    )
    assert not state.can_bootstrap(
        initiating_origin="https://qa.example",
        method="POST",
        raw_url=f"{base}?__clerk_api_version=../bad",
        body_empty=True,
    )


def test_is_persistent_transport_classification():
    assert is_persistent_transport("xhr", "https://practice.expandtesting.com/socket.io/?EIO=4&transport=polling")
    assert is_persistent_transport("eventsource", "https://example.com/updates")
    assert is_persistent_transport("websocket", "wss://example.com/ws")
    assert not is_persistent_transport("script", "https://example.com/socket.io/socket.io.js")
    assert not is_persistent_transport("fetch", "https://example.com/api/products")


@pytest.mark.anyio
async def test_advancing_splash_progress_not_cut_off_when_auth_blocked():
    class ProgressSplash(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>SenTinal</title>"
                b"<main><div role='progressbar' aria-valuenow='10'>10%</div>"
                b"<p>Loading AI Detection Models...</p></main>"
                b"<script>"
                b"let pct = 10;"
                b"const timer = setInterval(() => {"
                b"  pct += 25;"
                b"  if (pct >= 100) {"
                b"    clearInterval(timer);"
                b"    document.querySelector('main').innerHTML = '<h1>SenTinal Ready</h1><p>Scanner dashboard loaded.</p>';"
                b"  } else {"
                b"    const bar = document.querySelector('[role=progressbar]');"
                b"    bar.setAttribute('aria-valuenow', String(pct));"
                b"    bar.textContent = pct + '%';"
                b"  }"
                b"}, 400);"
                b"</script></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), ProgressSplash)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="domcontentloaded")
            net.auth_dependency_blocked_at = monotonic()
            net.auth_dependency_blocked_reason = "Clerk bootstrap blocked"
            rendering = await observe_rendering(page, net, 8_000)
            assert rendering.content_visible is True
            assert rendering.status == "partial"
            assert rendering.disposition == "policy_restricted"
            assert rendering.timed_out is False
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_black_on_black_dashboard_never_reports_visible_content():
    class BlackOnBlack(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>Dashboard</title>"
                b"<style>html,body{background:#000;color:#000;margin:0;}</style>"
                b"<body><main><h1>Hidden Heading</h1><p>Same color as background.</p></main></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), BlackOnBlack)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            rendering = await observe_rendering(page, net, 1_500)
            assert rendering.content_visible is False
            assert rendering.status == "incomplete"
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_persistent_socketio_does_not_timeout_readiness():
    class SocketIOSite(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/socket.io/"):
                time.sleep(8)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"0{}")
                except OSError:
                    pass
                return
            payload = (
                b"<!doctype html><html lang=en><title>Dynamic Content</title>"
                b"<body><main><h1>Dynamic Content</h1><p>Practice content visible immediately.</p></main>"
                b"<script>fetch('/socket.io/?EIO=4&transport=polling').catch(() => {});</script></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            self.send_error(405)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SocketIOSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="domcontentloaded")
            rendering = await observe_rendering(page, net, 10_000)
            assert rendering.timed_out is False
            assert rendering.content_visible is True
            assert rendering.status == "partial"
            assert rendering.waited_ms < 6_000
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_unapproved_critical_dependencies_stop_early_without_timeout():
    class BlockedCssSite(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>Shop</title>"
                b"<link rel='stylesheet' href='https://cdnjs.cloudflare.com/ajax/libs/app.css'>"
                b"<body><main></main></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), BlockedCssSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(
            browser, target, Budget(request_limit=40), observe_dependencies=True
        ) as (page, net):
            await page.goto(str(target.url), wait_until="domcontentloaded")
            rendering = await observe_rendering(page, net, 12_000)
            assert rendering.timed_out is False
            assert rendering.status == "incomplete"
            assert rendering.disposition == "policy_restricted"
            assert rendering.waited_ms < 5_000
            assert any("origin approval" in r.lower() for r in rendering.reasons)
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_child_route_settles_without_entry_script_floor():
    class ChildRoute(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>Child</title>"
                b"<body><main><h1>Results</h1><p>Child route rendered cleanly.</p></main>"
                b"<script>window.child = true;</script></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), ChildRoute)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            rendering = await observe_rendering(page, net, 12_000, is_child_route=True)
            assert rendering.status == "settled"
            assert rendering.timed_out is False
            assert rendering.waited_ms < 2_200
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_proxy_saturation_returns_503_instead_of_silent_drop(monkeypatch):
    monkeypatch.setattr(egress_proxy, "MAX_PROXY_CONNECTIONS", 1)
    release = asyncio.Event()

    async def slow_handle(_r, w, _p, _k):
        await release.wait()
        w.close()

    monkeypatch.setattr(egress_proxy, "handle_proxy_client", slow_handle)
    server = await egress_proxy.serve_egress_proxy(host="127.0.0.1", port=0, key="a" * 64)
    port = server.sockets[0].getsockname()[1]
    try:
        r1, w1 = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.05)
        r2, w2 = await asyncio.open_connection("127.0.0.1", port)
        status_line = await asyncio.wait_for(r2.readline(), 2)
        assert status_line.startswith(b"HTTP/1.1 503 ")
        w2.close()
        release.set()
        w1.close()
    finally:
        server.close()
        await server.wait_closed()


def test_release_gate_evaluator_reports_metrics_and_affected_sites():
    attempts = [
        {
            "target": "https://slow.example/",
            "repetition": 1,
            "device": "desktop",
            "api_status": 200,
            "duration_ms": 21_060,
            "observation": {
                "coverage": {"complete": True, "settled_pages": 1, "visited_pages": 1},
                "graph": {"nodes": [{"url": "https://slow.example/"}]},
                "timings": [{"stage": "browser_close", "outcome": "ok"}],
                "pages": [{
                    "url": "https://slow.example/",
                    "route_url": "https://slow.example/",
                    "http_status": 200,
                    "rendering": {"status": "settled", "disposition": "rendered", "content_visible": True, "resource_evidence": []},
                    "screenshot_captured": True,
                    "accessibility": "complete",
                }],
            },
        },
        {
            "target": "https://clerk.example/",
            "repetition": 1,
            "device": "desktop",
            "api_status": 200,
            "duration_ms": 2_900,
            "observation": {
                "coverage": {"complete": False, "settled_pages": 0, "visited_pages": 1},
                "graph": {"nodes": [{"url": "https://clerk.example/"}]},
                "timings": [{"stage": "browser_close", "outcome": "ok"}],
                "pages": [{
                    "url": "https://clerk.example/",
                    "route_url": "https://clerk.example/",
                    "http_status": 200,
                    "rendering": {
                        "status": "incomplete",
                        "disposition": "policy_restricted",
                        "content_visible": False,
                        "resource_evidence": [{
                            "resource_type": "xhr",
                            "method": "POST",
                            "url": "https://demo.clerk.accounts.dev/v1/dev_browser",
                            "kind": "non_passive_method",
                            "reason": "Only GET and HEAD are allowed.",
                            "count": 1,
                        }],
                    },
                    "screenshot_captured": True,
                    "accessibility": "complete",
                }],
            },
        },
    ]
    metrics = score(attempts)
    gates = release_gates(metrics)
    details = explain_gate_failures(metrics, gates, attempts)
    failed_names = {item["gate"] for item in details["failed_gates"]}
    assert {"eligible_complete_scans", "eligible_content_verified_pages", "p95_under_20_seconds"} <= failed_names
    assert len(details["affected_entries"]) == 2
    report = format_gate_report(metrics, gates, attempts)
    assert "https://clerk.example/" in report
    assert "https://slow.example/" in report
    assert "non_passive_method=1" in report
    assert "21060 ms" in report


def _attempt(target, http_status, disposition, evidence=None):
    return {
        "target": target,
        "repetition": 1,
        "device": "desktop",
        "api_status": 200,
        "duration_ms": 1_000,
        "observation": {
            "coverage": {"complete": False, "settled_pages": 0, "visited_pages": 1},
            "graph": {"nodes": [{"url": target}]},
            "timings": [{"stage": "browser_close", "outcome": "ok"}],
            "pages": [{
                "url": target,
                "route_url": target,
                "http_status": http_status,
                "rendering": {
                    "status": "incomplete",
                    "disposition": disposition,
                    "content_visible": False,
                    "resource_evidence": evidence or [],
                },
                "screenshot_captured": True,
                "accessibility": "complete",
                "failed_requests": [],
            }],
        },
    }


def test_bare_http_403_is_not_policy_restricted():
    metrics = score([
        _attempt("https://forbidden.example/", 403, "incomplete"),
        _attempt(
            "https://blocked-dependency.example/",
            403,
            "policy_restricted",
            evidence=[{
                "resource_type": "script",
                "method": "GET",
                "url": "https://cdn.example/app.js",
                "kind": "approval_required",
                "reason": "Cross-origin request blocked.",
                "count": 1,
            }],
        ),
    ])
    assert metrics["attempt_statuses"] == {"incomplete": 1, "policy_restricted": 1}


@pytest.mark.anyio
async def test_white_text_on_dark_gradient_is_still_visible_content():
    class GradientHero(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = (
                b"<!doctype html><html lang=en><title>Gradient</title>"
                b"<style>body{margin:0;background-image:linear-gradient(#09090b,#18181b);color:#fff;}</style>"
                b"<body><main><h1>Hero Title</h1><p>Visible white text on dark gradient.</p></main></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), GradientHero)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            rendering = await observe_rendering(page, net, 4_000)
            assert rendering.content_visible is True
            assert rendering.status == "settled"
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_slow_parser_blocking_head_script_handles_null_body():
    class SlowParserSite(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow-parser.js":
                time.sleep(0.9)
                payload = b"window.parserLoaded = true;"
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            payload = (
                b"<!doctype html><html lang=en><head><meta charset=utf-8>"
                b"<title>Slow Parser</title><script src='/slow-parser.js'></script></head>"
                b"<body><main><h1>Parser Ready</h1><p>Rendered after head script.</p></main></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowParserSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="commit")
            rendering = await observe_rendering(page, net, 8_000)
            assert rendering.status == "settled"
            assert rendering.content_visible is True
            assert rendering.timed_out is False
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
@pytest.mark.parametrize(("status_code", "disposition"), [
    (403, "incomplete"),
    (407, "incomplete"),
    (429, "incomplete"),
    (401, "authentication_required"),
])
async def test_empty_access_denial_dispositions(status_code, disposition):
    class EmptyDeniedSite(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status_code)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), EmptyDeniedSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        async with browser_session(target) as browser, open_page(browser, target, Budget(request_limit=40)) as (page, net):
            await page.goto(str(target.url), wait_until="load")
            rendering = await observe_rendering(page, net, 12_000, status_code=status_code)
            assert rendering.timed_out is False
            assert rendering.disposition == disposition
            assert any(f"empty HTTP {status_code}" in reason for reason in rendering.reasons)
            assert rendering.waited_ms < 2_500
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
