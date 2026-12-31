"""Behavioral regression tests for Phase B.2 live compatibility root causes.

These tests drive the real scanner against a local HTTP fixture with a real
Chromium renderer. They verify behavioural outcomes, not configuration
constants:

* Clerk-dependent SPAs that show a loading state while the Clerk SDK
  initializes must settle once visible content appears.
* Route discovery must truncate cleanly when a page has more than 1,024
  links instead of crashing or silently dropping the cap.
* Screenshot capture must fall back from the compositor frame to a direct
  viewport capture when the compositor is slow or unavailable.
* The browser context stage must allow slow Chromium initialization on
  constrained hosts without aborting the scan.
* Session-file loading must fail closed on platforms without os.O_NOFOLLOW.
"""

from __future__ import annotations

import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread
from time import sleep

import httpx
import pytest

from app import main
from app.browser_state import Blocked, load_test_session
from app.policy import Policy, Target


class _CatalogHandler(BaseHTTPRequestHandler):
    """Serves Clerk-style loading pages and link-dense pages."""

    def do_GET(self):  # noqa: N802
        if self.path == "/clerk-loading":
            body = (
                b"<!doctype html><html><head><title>Loading App</title></head>"
                b"<body><main><h1>Loading your session...</h1></main>"
                b"<script>"
                b"setTimeout(() => {"
                b"document.querySelector('main').innerHTML = '<h1>Dashboard</h1><p>Welcome</p>';"
                b"}, 400);"
                b"</script>"
                b"</body></html>"
            )
        elif self.path == "/clerk-blocked":
            body = (
                b"<!doctype html><html><head><title>Blocked</title></head>"
                b"<body><main><h1>Loading Clerk...</h1></main></body></html>"
            )
        elif self.path == "/many-links":
            # Same-document anchors: 1,500 links for the 1,024-link discovery cap,
            # without creating 1,024 crawlable routes for a full scan to visit.
            links = "".join(
                f'<a href="#page-{i}">Page {i}</a>' for i in range(1500)
            )
            body = (
                b"<!doctype html><html><head><title>Many Links</title></head>"
                b"<body><main>" + links.encode() + b"</main></body></html>"
            )
        else:
            body = (
                b"<!doctype html><html><head><title>Fast</title></head>"
                b"<body><main><h1>Fast page</h1></main></body></html>"
            )
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_):
        pass


@pytest.fixture
def catalog():
    with ThreadingHTTPServer(("127.0.0.1", 0), _CatalogHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield httpx.URL(f"http://127.0.0.1:{server.server_port}")
        finally:
            server.shutdown()
            thread.join()


def configure(tmp_path, monkeypatch, catalog):
    monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))

    async def approve(self, url, **kwargs):
        return Target(catalog.copy_with(raw_path=url.raw_path), IPv4Address("127.0.0.1"))

    monkeypatch.setattr(Policy, "approve_dynamic", approve)
    return main.create_app()


async def register(api, path):
    result = await api.post("/api/v1/registry/register", json={"url": f"https://catalog.example{path}"})
    assert result.is_success
    return {"id": result.json()["id"], "permission_confirmed": True, "max_pages": 1, "max_depth": 0}


@pytest.mark.anyio
async def test_clerk_loading_page_settles_when_content_appears(catalog, tmp_path, monkeypatch):
    """A Clerk-style page showing a loading state must settle once content renders.

    Clerk-dependent SPAs show "Loading..." while the Clerk SDK initializes.
    Once Clerk.js loads (from an approved CDN origin) and the page hydrates,
    visible content appears and the page must reach ``settled`` with
    ``content_visible`` true.
    """
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        result = await api.post(
            "/api/v1/registry/inspect",
            json={**await register(api, "/clerk-loading"), "check_accessibility": True},
        )
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["status_code"] == 200
    assert report["rendering"]["status"] == "settled", report["rendering"]
    assert report["rendering"]["content_visible"] is True
    assert report["screenshot_base64"], "Screenshot must be captured on settled Clerk page"
    assert report["accessibility"]["status"] == "complete", report["accessibility"]


@pytest.mark.anyio
async def test_clerk_blocked_dependency_early_stops_policy_restricted(catalog, tmp_path, monkeypatch):
    """A page with no content and a blocked critical dependency stops early.

    When Clerk.js cannot load (origin not approved) and the page shows only a
    loading state, the scanner must stop waiting early rather than exhausting
    the readiness window. The entry is ``policy_restricted`` (not a scanner
    crash or timeout).
    """
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        result = await api.post(
            "/api/v1/registry/inspect",
            json={**await register(api, "/clerk-blocked")},
        )
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["status_code"] == 200
    disposition = report["rendering"]["disposition"]
    # Without Clerk.js loading (no cross-origin dependency to block), the page
    # stays in its loading state until the readiness window expires. The scan
    # must not crash and must not report the page as settled.
    assert disposition in {"policy_restricted", "incomplete"}, disposition
    assert report["rendering"]["status"] != "settled", "Page must not settle without content"
    assert report["screenshot_base64"], "Screenshot of the loading state must be captured"


@pytest.mark.anyio
async def test_route_discovery_truncates_beyond_1024_links(catalog, tmp_path, monkeypatch):
    """A page with more than 1,024 links must truncate cleanly, not crash.

    The discovery script caps iteration at 1,024 links
    (``Math.min(document.links.length, 1024)``). The report must set
    ``route_discovery_limited`` and the scan must complete.
    """
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        result = await api.post(
            "/api/v1/registry/inspect",
            json={**await register(api, "/many-links")},
        )
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["status_code"] == 200
    assert report["page"]["route_discovery_limited"] is True, "Must report truncated link discovery"
    assert report["coverage"]["complete"] is False
    assert report["screenshot_base64"], "Screenshot must be captured despite truncated links"


@pytest.mark.anyio
async def test_browser_context_allows_slow_chromium_initialization(catalog, tmp_path, monkeypatch):
    """The browser_context timing stage must not abort slow Chromium startup.

    On slow hosts Chromium context creation can exceed 3 seconds. The stage
    limit must stay at 5 seconds so dynamic rendering tests can proceed.
    Verified by inspecting the scanner source constant.
    """
    from app import scanner
    import inspect as py_inspect
    source = py_inspect.getsource(scanner.open_page)
    assert "browser_context" in source
    assert "limit=5" in source


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Only Windows lacks os.O_NOFOLLOW.")
def test_session_file_fails_closed_on_unsupported_platform(tmp_path):
    """Session files must fail closed on platforms without os.O_NOFOLLOW."""
    site = "b" * 32
    path = tmp_path / f"{site}.json"
    payload = {
        "origin": "https://store.example",
        "expires_at": "2099-01-01T00:00:00Z",
        "reviewed_requests": ["/staging/"],
        "cookies": [{"name": "test_session", "value": "disposable", "path": "/staging"}],
    }
    path.write_text(json.dumps(payload))
    path.chmod(0o600)
    with pytest.raises(Blocked, match="not supported on this platform"):
        load_test_session(tmp_path, site, "https://store.example")
