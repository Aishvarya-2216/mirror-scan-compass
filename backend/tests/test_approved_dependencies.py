"""Exercise opt-in asset delivery with controlled DNS, transport and Chromium."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread

import httpx
import pytest

from app import policy, scanner
from app.main import create_app
from app.network import MAX_RESOURCE_BYTES, Budget, DependencyClient, Network
from app.policy import Blocked, Policy, Target, parse_dependency_origins

ASSETS = "https://assets.fixture.example"
ADDRESS = IPv4Address("93.184.216.34")
REGISTERED = "https://app.fixture.example"
ENTRY = b"""<!doctype html><title>SPA fixture</title>
<link rel="stylesheet" crossorigin="anonymous" href="https://assets.fixture.example/app.css">
<div id="app" aria-busy="true">Loading...</div>
<script src="https://assets.fixture.example/sdk.js" crossorigin="anonymous"></script>
"""
SCRIPT = b"""setTimeout(() => {
    const app = document.querySelector('#app');
    app.removeAttribute('aria-busy');
    app.textContent = 'Dashboard loaded';
    document.title = app.textContent;
    fetch('https://assets.fixture.example/session').catch(() => {});
}, 400);
"""
CSS = b"""@font-face { font-family: Fixture; src: url(fixture.woff2) format("woff2"); }
#app {font-family: Fixture, sans-serif}"""


@pytest.fixture
def spa_server():
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(ENTRY)))
            self.end_headers()
            self.wfile.write(ENTRY)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield httpx.URL(f"http://127.0.0.1:{server.server_port}/")
        finally:
            server.shutdown()


def setup_app(tmp_path, monkeypatch, spa_server, transport):
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))
    monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")
    resolve = []

    def dns(host, port):
        resolve.append((host, port))
        return [str(ADDRESS)]

    monkeypatch.setattr(policy, "default_dns_resolver", dns)
    original_approve = Policy.approve_dynamic
    original_client = scanner.target_client

    async def approve(self, url, *, registered_host, registered_origin):
        if registered_origin == REGISTERED:
            return Target(spa_server, IPv4Address("127.0.0.1"))
        return await original_approve(self, url, registered_host=registered_host, registered_origin=registered_origin)

    def target_client(target, proxy_url):
        if target.url.host == "assets.fixture.example":
            return DependencyClient(target, httpx.AsyncClient(
                transport=httpx.MockTransport(transport),
                event_hooks={"request": [scanner.strip_cookie]}, trust_env=False,
            ), False)
        return original_client(target, proxy_url)

    monkeypatch.setattr(Policy, "approve_dynamic", approve)
    monkeypatch.setattr(scanner, "target_client", target_client)
    return create_app(), resolve


async def register(api):
    response = await api.post("/api/v1/registry/register", json={"url": REGISTERED})
    assert response.status_code == 200, response.text
    return {"id": response.json()["id"], "permission_confirmed": True}


@pytest.mark.anyio
async def test_bounded_spa_uses_only_explicitly_approved_assets(tmp_path, monkeypatch, spa_server):
    font = (Path(__file__).parents[2] / "public/fonts/geist.woff2").read_bytes()
    received = []

    def asset(request):
        received.append(request.url.path)
        assert request.url.host == str(ADDRESS)
        assert request.extensions["sni_hostname"] == "assets.fixture.example"
        assert request.headers["host"] == "assets.fixture.example"
        assert "cookie" not in request.headers and "authorization" not in request.headers
        payload, mime = {
            "/sdk.js": (SCRIPT, "text/javascript"),
            "/app.css": (CSS, "text/css"),
            "/fixture.woff2": (font, "font/woff2"),
        }[request.url.path]
        return httpx.Response(200, stream=httpx.ByteStream(payload), headers={
            "Content-Type": mime, "Access-Control-Allow-Origin": str(spa_server).rstrip("/"),
            "Set-Cookie": "fixture=ignored; Path=/",
        })

    app, resolutions = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        endpoint = "/api/v1/registry/inspect"
        missing_consent = await api.post(endpoint, json={**site, "dependency_origins": [ASSETS]})
        assert missing_consent.status_code == 403
        assert not resolutions and not received

        strict = await api.post(endpoint, json=site)
        assert strict.status_code == 200, strict.text
        strict_report = strict.json()
        assert strict_report["page"]["status_code"] == 200
        assert strict_report["rendering"]["status"] == "incomplete"
        assert any("loading indicator" in reason for reason in strict_report["rendering"]["reasons"])
        assert any("script request from " + ASSETS in reason for reason in strict_report["rendering"]["reasons"])
        assert not resolutions and not received

        approved = await api.post(endpoint, json={
            **site, "dependency_origins": [ASSETS], "dependencies_confirmed": True,
        })
        assert approved.status_code == 200, approved.text
        report = approved.json()
        assert report["page"]["title"] == "Dashboard loaded"
        assert report["rendering"]["status"] == "partial"
        assert report["approved_dependency_origins"] == [ASSETS]
        assert report["screenshot_base64"]
        assert sorted(received) == ["/app.css", "/fixture.woff2", "/sdk.js"]
        assert resolutions == [("assets.fixture.example", 443)]
        assert any("fetch request from " + ASSETS in reason for reason in report["rendering"]["reasons"])
        assert report["response_bytes"] >= len(SCRIPT) + len(CSS) + len(font)

        # The previous authorization is neither persisted nor inherited by the next scan.
        strict_again = await api.post(endpoint, json=site)
        assert strict_again.status_code == 200
        assert strict_again.json()["approved_dependency_origins"] == []
        assert strict_again.json()["rendering"]["status"] == "incomplete"
        assert len(received) == 3


@pytest.mark.anyio
async def test_revocation_cancels_an_active_dependency_fetch(tmp_path, monkeypatch, spa_server):
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def asset(_request):
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    app, _ = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        async with asyncio.timeout(12):
            running = asyncio.create_task(api.post("/api/v1/registry/inspect", json={
                **site, "dependency_origins": [ASSETS], "dependencies_confirmed": True,
            }))
            await started.wait()
            revoked = await api.post("/api/v1/registry/revoke", json={"id": site["id"]})
            assert revoked.status_code == 200, revoked.text
            inspected = await running
            assert inspected.status_code == 403
            assert stopped.is_set()


@pytest.mark.parametrize("entry", [
    "http://assets.fixture.example", "https://*.fixture.example",
    "https://assets.fixture.example/scripts.js", "https://assets.fixture.example/?v=1",
    "https://assets.fixture.example:444", "https://localhost",
    "https://169.254.169.254", "https://user@assets.fixture.example",
])
def test_dependency_scope_accepts_only_public_https_origins(entry):
    with pytest.raises(ValueError):
        parse_dependency_origins([entry], REGISTERED)


@pytest.mark.anyio
async def test_dependency_dns_rejects_mixed_public_and_private_answers():
    resolver = Policy(frozenset(), None, resolver=lambda *_: [str(ADDRESS), "127.0.0.1"])
    with pytest.raises(Blocked, match="non-public"):
        await resolver.approve_dependencies(parse_dependency_origins([ASSETS], REGISTERED))


@pytest.mark.anyio
async def test_dependency_fetch_denies_active_requests_redirects_and_non_asset_responses():
    visited = []

    def asset(request):
        visited.append(request.url.path)
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"Location": "https://other.fixture.example/sdk.js"})
        if request.url.path == "/html":
            return httpx.Response(200, headers={"Content-Type": "text/html"})
        if request.url.path == "/large":
            return httpx.Response(200, headers={
                "Content-Type": "text/javascript", "Content-Length": str(MAX_RESOURCE_BYTES + 1),
            })
        return httpx.Response(200, stream=httpx.ByteStream(b"asset"), headers={
            "Content-Type": "text/javascript", "Set-Cookie": "private=ignored",
            "Access-Control-Allow-Origin": "https://other.fixture.example",
            "Access-Control-Allow-Credentials": "true",
        })

    budget = Budget()
    async with httpx.AsyncClient(transport=httpx.MockTransport(asset)) as client:
        network = Network(Target(httpx.URL(REGISTERED), ADDRESS), client, budget, dependencies={
            ASSETS: DependencyClient(Target(httpx.URL(ASSETS), ADDRESS), client, False),
        })
        for method, url, kind in [
            ("GET", ASSETS + "/navigate", "document"),
            ("GET", ASSETS + "/api", "xhr"),
            ("POST", ASSETS + "/script", "script"),
            ("GET", ASSETS + "/script?token=fixture", "script"),
            ("GET", "https://other.fixture.example/unknown", "script"),
        ]:
            with pytest.raises(Blocked):
                await network.fetch(method, url, resource_type=kind)
        with pytest.raises(Blocked, match="credential"):
            await network.fetch("GET", ASSETS + "/script", resource_type="script", authorization=True)
        assert not visited

        for path in ("/redirect", "/html", "/large"):
            with pytest.raises(Blocked):
                await network.fetch("GET", ASSETS + path, resource_type="script")
        assert visited == ["/redirect", "/html", "/large"]

        with pytest.raises(Blocked, match="CORS"):
            await network.fetch("GET", ASSETS + "/script", resource_type="script", cors_required=True)
        status, headers, body = await network.fetch("GET", ASSETS + "/script", resource_type="script")
        assert (status, body) == (200, b"asset")
        assert "access-control-allow-origin" not in headers
        assert "access-control-allow-credentials" not in headers
        assert "set-cookie" not in headers
        assert budget.bytes_read == len(body) and budget.requests == 11
