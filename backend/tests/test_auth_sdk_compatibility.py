"""Behavioral test for general auth SDK compatibility.

Verifies that the scanner auto-approves authentication provider SDK CDNs
(e.g. cdn.clerk.com) as read-only dependencies without per-site manifest
entries, and that pages with auth loading states settle correctly.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread

import httpx
import pytest

from app import main
from app.policy import Policy, Target


class _AuthCatalogHandler(BaseHTTPRequestHandler):
    """Serves auth-app pages and stubbed auth SDK responses."""

    def _cdn_url(self, path: str = "/clerk.js") -> str:
        # cdn.clerk.com must resolve to the local stub server, so use the
        # server's port and let the test pin map cdn.clerk.com to localhost.
        return f"http://cdn.clerk.com:{self.server.server_port}{path}"

    def do_GET(self):  # noqa: N802
        if self.path == "/clerk-gate":
            body = (
                b"<!doctype html><html><head><title>Clerk Gate</title></head>"
                b"<body><main><h1>Loading your session...</h1></main>"
                b"<script async src=\"" + self._cdn_url().encode() + b"\"></script>"
                b"<script>setTimeout(() => {"
                b"document.querySelector('main').innerHTML = '<h1>Sign in</h1>'"
                b"<p>Please sign in to continue.</p>"
                b"<input type=\"email\" placeholder=\"Email\">"
                b"<input type=\"password\" placeholder=\"Password\">"
                b"<button type=\"submit\">Sign in</button>"
                b"}, 200);</script></body></html>"
            )
        elif self.path == "/clerk-content":
            body = (
                b"<!doctype html><html><head><title>Clerk Content</title></head>"
                b"<body><main><h1>Loading your session...</h1></main>"
                b"<script async src=\"" + self._cdn_url().encode() + b"\"></script>"
                b"<script>setTimeout(() => {"
                b"document.querySelector('main').innerHTML = '<h1>Dashboard</h1><p>Welcome back.</p>';"
                b"}, 200);</script></body></html>"
            )
        elif self.path.startswith("/clerk.js") or self.path.startswith("/_clerk"):
            # Stub the Clerk SDK response (read-only JS).
            body = b"window.__clerkStub = { initialized: true };"
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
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
    with ThreadingHTTPServer(("127.0.0.1", 0), _AuthCatalogHandler) as server:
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
        # Map catalog.example to the local HTTP server.
        return Target(catalog.copy_with(raw_path=url.raw_path), IPv4Address("127.0.0.1"))

    monkeypatch.setattr(Policy, "approve_dynamic", approve)

    # Mock the auth SDK pre-approval to map cdn.clerk.com to the local server
    # while preserving the real origin so the Network dependency lookup matches.
    from app import inspection as insp
    original_pin = insp._pin_auth_sdk_origin

    async def pin(raw_origin):
        if raw_origin in ("https://cdn.clerk.com", "http://cdn.clerk.com"):
            # Map cdn.clerk.com to the local stub server on the catalog port.
            return Target(httpx.URL(f"http://cdn.clerk.com:{catalog.port}/clerk.js"), IPv4Address("127.0.0.1"))
        return await original_pin(raw_origin)

    monkeypatch.setattr(insp, "_pin_auth_sdk_origin", pin)
    return main.create_app()


async def register(api, path):
    result = await api.post("/api/v1/registry/register", json={"url": f"http://catalog.example{path}"})
    assert result.is_success
    return {"id": result.json()["id"], "permission_confirmed": True, "max_pages": 1, "max_depth": 0}


@pytest.mark.anyio
async def test_clerk_sdk_origin_auto_approved_and_page_settles(catalog, tmp_path, monkeypatch):
    """The scanner must auto-approve cdn.clerk.com and settle the page.

    Without the general auth SDK mechanism, cdn.clerk.com would be blocked
    and the page would stay in a loading state with disposition
    policy_restricted. With the mechanism, the SDK loads, the page settles
    with authentication_required (sign-in gate) or rendered (content).
    """
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        result = await api.post(
            "/api/v1/registry/inspect",
            json={**await register(api, "/clerk-gate")},
        )
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["status_code"] == 200
    print(f"GATE REPORT: disposition={report['rendering']['disposition']} status={report['rendering']['status']} reasons={report['rendering']['reasons']}")
    # The page must not be policy_restricted (which would mean cdn.clerk.com was blocked)
    assert report["rendering"]["disposition"] in {"rendered", "authentication_required"}, (
        f"Expected not policy_restricted, got: {report['rendering']['disposition']}. "
        f"Reasons: {report['rendering']['reasons']}"
    )
    assert report["rendering"]["status"] == "settled", report["rendering"]
    assert report["screenshot_base64"], "Screenshot must be captured on settled page"


@pytest.mark.anyio
async def test_clerk_sdk_content_page_renders(catalog, tmp_path, monkeypatch):
    """A Clerk page with simulated session must render content and settle as rendered."""
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        result = await api.post(
            "/api/v1/registry/inspect",
            json={**await register(api, "/clerk-content")},
        )
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["status_code"] == 200
    assert report["rendering"]["disposition"] == "rendered", report["rendering"]
    assert report["rendering"]["status"] == "settled"
    assert report["screenshot_base64"]
