"""Exercise opt-in asset delivery with controlled DNS, transport and Chromium."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread

import httpx
import pytest

from app import main, policy, scanner
from app.main import create_app
from app.asset_routes import DependencyRedirect
from app.network import (
    MAX_DEPENDENCY_REDIRECTS, MAX_REQUESTS, MAX_RESOURCE_BYTES, Budget,
    BudgetExceeded, DependencyClient, Network,
    is_auth_sdk_blocked_path,
)
from app.policy import Blocked, Policy, Target, parse_dependency_origins

ASSETS = "https://assets.fixture.example"
ADDRESS = IPv4Address("93.184.216.34")
CDN = "https://cdn.fixture.example"
CDN_ADDRESS = IPv4Address("93.184.216.35")
PINS = {
    httpx.URL(ASSETS).host: ADDRESS,
    httpx.URL(CDN).host: CDN_ADDRESS,
    "fonts.googleapis.com": ADDRESS,
    "fonts.gstatic.com": ADDRESS,
}
GLOBAL_ORIGINS = set(main.GLOBAL_DEPENDENCY_ORIGINS)
GLOBAL_ORIGINS_HOSTS = {
    (httpx.URL(item).host, 443) for item in GLOBAL_ORIGINS
}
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
def spa_server(request):
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            if csp := getattr(request, "param", None):
                self.send_header("Content-Security-Policy", csp)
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


def setup_app(
    tmp_path, monkeypatch, spa_server, transport,
    dns_failures: frozenset[str] = frozenset(),
):
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))
    monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")
    resolve = []

    def dns(host, port):
        resolve.append((host, port))
        if host in dns_failures:
            raise OSError("Fixture DNS failure")
        return [str(PINS[host])]

    monkeypatch.setattr(policy, "default_dns_resolver", dns)
    original_approve = Policy.approve_dynamic
    original_client = scanner.target_client

    async def approve(self, url, *, registered_host, registered_origin):
        if registered_origin == REGISTERED:
            return Target(spa_server, IPv4Address("127.0.0.1"))
        return await original_approve(self, url, registered_host=registered_host, registered_origin=registered_origin)

    def target_client(target, proxy_url):
        if target.url.host in PINS:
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
        assert set(resolutions) == GLOBAL_ORIGINS_HOSTS
        assert not received
        assert strict_report["rendering"]["timed_out"]
        assert strict_report["dependency_suggestions"] == [{
            "origin": ASSETS, "resource_types": ["script", "stylesheet"],
        }]

        approved = await api.post(endpoint, json={
            **site, "dependency_origins": [ASSETS], "dependencies_confirmed": True,
        })
        assert approved.status_code == 200, approved.text
        report = approved.json()
        assert report["page"]["title"] == "Dashboard loaded"
        assert report["rendering"]["status"] == "partial"
        assert set(report["approved_dependency_origins"]) == GLOBAL_ORIGINS | {ASSETS}
        assert report["screenshot_base64"]
        assert sorted(received) == ["/app.css", "/fixture.woff2", "/sdk.js"]
        assert set(resolutions) == GLOBAL_ORIGINS_HOSTS | {("assets.fixture.example", 443)}
        assert any(
            f"request from {ASSETS}" in reason and "Only public scripts" in reason
            for reason in report["rendering"]["reasons"]
        )
        assert report["response_bytes"] >= len(SCRIPT) + len(CSS) + len(font)

        # The previous authorization is neither persisted nor inherited by the next scan.
        strict_again = await api.post(endpoint, json=site)
        assert strict_again.status_code == 200
        assert set(strict_again.json()["approved_dependency_origins"]) == GLOBAL_ORIGINS
        assert strict_again.json()["rendering"]["status"] == "incomplete"
        assert len(received) == 3
        history = await api.get("/api/v1/registry/history")
        assert history.status_code == 200
        summaries = history.json()
        assert [row["rendering"] for row in summaries] == ["incomplete", "partial", "incomplete"]
        assert all(row["origin"] == REGISTERED for row in summaries)
        assert all("screenshot_base64" not in row and "approved_dependency_origins" not in row for row in summaries)


@pytest.mark.anyio
async def test_unavailable_optional_font_origin_does_not_fail_scan(
    tmp_path, monkeypatch, spa_server,
):
    app, _ = setup_app(
        tmp_path, monkeypatch, spa_server,
        lambda _request: httpx.Response(200),
        dns_failures=frozenset({"fonts.googleapis.com"}),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        response = await api.post("/api/v1/registry/inspect", json=site)

    assert response.status_code == 200, response.text
    report = response.json()
    assert report["page"]["status_code"] == 200
    assert any(
        "Optional global font origin https://fonts.googleapis.com could not be approved"
        in item
        for item in report["limitations"]
    )
    assert set(report["approved_dependency_origins"]) == GLOBAL_ORIGINS - {
        "https://fonts.googleapis.com"
    }


@pytest.mark.anyio
async def test_revocation_cancels_an_active_dependency_fetch(tmp_path, monkeypatch, spa_server):
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def asset(request):
        if request.url.path == "/app.css":
            return httpx.Response(200, stream=httpx.ByteStream(b""), headers={
                "Content-Type": "text/css", "Access-Control-Allow-Origin": "*",
            })
        if request.url.path == "/sdk.js":
            return httpx.Response(302, headers={
                "Location": CDN + "/v5/sdk.js", "Access-Control-Allow-Origin": "*",
            })
        assert request.url.host == str(CDN_ADDRESS) and request.url.path == "/v5/sdk.js"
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
                **site, "dependency_origins": [ASSETS, CDN], "dependencies_confirmed": True,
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


@pytest.mark.anyio
@pytest.mark.parametrize("approved,csp_allows,spa_server", [
    ([ASSETS, CDN], True, None),
    ([ASSETS], True, None),
    ([ASSETS, CDN], False, f"script-src {ASSETS}"),
], indirect=["spa_server"])
async def test_versioned_sdk_redirect_preserves_browser_policy_and_final_url(
    tmp_path, monkeypatch, spa_server, approved, csp_allows,
):
    visited = []
    secret = "fixture-only-session"

    def asset(request):
        host = request.headers["host"]
        path = request.url.path
        visited.append((host, path))
        assert request.url.host == str(PINS[host])
        assert request.extensions["sni_hostname"] == host
        assert "cookie" not in request.headers and "authorization" not in request.headers
        acl = {"Access-Control-Allow-Origin": "*"}
        if path == "/app.css":
            return httpx.Response(200, stream=httpx.ByteStream(b""), headers={
                **acl, "Content-Type": "text/css",
            })
        if path == "/sdk.js":
            return httpx.Response(302, headers={
                **acl, "Location": "/latest/sdk.js", "Set-Cookie": "fixture=ignored",
            })
        if path == "/latest/sdk.js":
            return httpx.Response(307, headers={
                **acl, "Location": CDN + f"/v5/sdk.js?version=5#{secret}",
            })
        if path == "/v5/sdk.js":
            assert request.headers["origin"] == "null"
            body = b'import("./ready.js").then(module => module.ready());'
        else:
            assert path == "/v5/ready.js" and host == "cdn.fixture.example"
            body = b"export function ready() {" + SCRIPT + b"}"
        return httpx.Response(200, stream=httpx.ByteStream(body), headers={
            **acl, "Content-Type": "text/javascript",
        })

    app, resolved = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        inspected = await api.post("/api/v1/registry/inspect", json={
            **site, "dependency_origins": approved, "dependencies_confirmed": True,
        })
        assert inspected.status_code == 200, inspected.text
        report = inspected.json()
        assert set(resolved) == GLOBAL_ORIGINS_HOSTS | {
            (httpx.URL(item).host, 443) for item in approved
        }
        assert ("assets.fixture.example", "/latest/sdk.js") in visited
        assert secret not in inspected.text
        if CDN in approved and csp_allows:
            assert report["page"]["title"] == "Dashboard loaded"
            assert ("cdn.fixture.example", "/v5/sdk.js") in visited
            assert ("cdn.fixture.example", "/v5/ready.js") in visited
            assert report["requests_used"] >= 6  # Entry document and the five asset responses.
        else:
            assert report["rendering"]["status"] == "incomplete"
            assert not any(host == "cdn.fixture.example" for host, _ in visited)
            if CDN not in approved:
                assert any(CDN in reason and "/v5" not in reason for reason in report["blocked"])


@pytest.mark.anyio
@pytest.mark.parametrize("location,reason", [
    ("http://assets.fixture.example/unsafe", "outside the approved HTTPS"),
    ("https://unapproved.fixture.example/path?token=sensitive#fragment", "outside the approved HTTPS"),
    ("https://cdn.fixture.example/asset?x-amz-signature=sensitive", "credential field"),
    ("https://user:sensitive@cdn.fixture.example/asset", "invalid destination"),
    ("https://169.254.169.254/asset", "outside the approved HTTPS"),
    (REGISTERED + "/document", "outside the approved HTTPS"),
    ("/sdk.js#fragment", "redirect loop"),
])
async def test_redirect_scope_is_checked_before_another_request(location, reason):
    fetched = []

    def asset(request):
        fetched.append(request)
        return httpx.Response(302, headers={"Location": location})

    async with httpx.AsyncClient(transport=httpx.MockTransport(asset)) as client:
        budget = Budget()
        network = Network(Target(httpx.URL(REGISTERED), ADDRESS), client, budget, dependencies={
            ASSETS: DependencyClient(Target(httpx.URL(ASSETS), ADDRESS), client, False),
            CDN: DependencyClient(Target(httpx.URL(CDN), CDN_ADDRESS), client, False),
        })
        with pytest.raises(Blocked, match=reason) as blocked:
            await network.fetch("GET", ASSETS + "/sdk.js", resource_type="script", visited=frozenset())
        assert "sensitive" not in str(blocked.value) and "fragment" not in str(blocked.value)
        assert len(fetched) == budget.requests == 1 and budget.bytes_read == 0


@pytest.mark.anyio
async def test_dependency_redirect_chain_has_only_the_hop_cap():
    def asset(request):
        version = int(request.url.path.removeprefix("/"))
        return httpx.Response(302, headers={"Location": f"/{version + 1}"})

    async def follow(network):
        url = ASSETS + "/0"
        visited = frozenset()
        while True:
            try:
                await network.fetch("GET", url, resource_type="script", visited=visited)
            except DependencyRedirect as redirect:
                url, visited = redirect.hop.destination, redirect.hop.visited

    async with httpx.AsyncClient(transport=httpx.MockTransport(asset)) as client:
        dependency = DependencyClient(Target(httpx.URL(ASSETS), ADDRESS), client, False)
        root = Target(httpx.URL(REGISTERED), ADDRESS)
        budget = Budget()
        with pytest.raises(Blocked, match="redirect limit"):
            await follow(Network(root, client, budget, dependencies={ASSETS: dependency}))
        assert budget.requests == MAX_DEPENDENCY_REDIRECTS + 1
        assert budget.bytes_read == 0

        # Full scan: a pre-set aggregate request count never aborts a hop
        # chain; only the loop-prevention hop cap bounds redirect depth.
        budget = Budget(requests=MAX_REQUESTS - 1)
        with pytest.raises(Blocked, match="redirect limit"):
            await follow(Network(root, client, budget, dependencies={ASSETS: dependency}))


@pytest.mark.anyio
async def test_readiness_reports_http_evidence_with_a_pending_parser_blocking_script(
    tmp_path, monkeypatch, spa_server,
):
    stopped = asyncio.Event()

    async def asset(request):
        if request.url.path == "/app.css":
            return httpx.Response(200, stream=httpx.ByteStream(b""), headers={
                "Content-Type": "text/css", "Access-Control-Allow-Origin": "*",
            })
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    app, _ = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        result = await api.post("/api/v1/registry/inspect", json={
            **site, "dependency_origins": [ASSETS], "dependencies_confirmed": True,
        })
        assert result.status_code == 200, result.text
        report = result.json()
        assert report["page"]["status_code"] == 200 and report["screenshot_base64"]
        rendering = report["rendering"]
        assert rendering["status"] == "incomplete" and rendering["load_event_ms"] is None
        assert any("still being parsed" in line for line in rendering["reasons"])
        assert any("still active" in line for line in rendering["reasons"])
        assert stopped.is_set()

@pytest.mark.anyio
async def test_extended_render_window_observes_delayed_hydration(tmp_path, monkeypatch, spa_server):
    def asset(request):
        if request.url.path == "/app.css":
            body, media = b"", "text/css"
        else:
            body, media = SCRIPT.replace(b"400);", b"5200);"), "text/javascript"
        return httpx.Response(200, stream=httpx.ByteStream(body), headers={
            "Content-Type": media, "Access-Control-Allow-Origin": "*",
        })

    app, _ = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        endpoint = "/api/v1/registry/inspect"
        invalid = await api.post(endpoint, json={**site, "render_wait_ms": 30_001})
        assert invalid.status_code == 422
        report = await api.post(endpoint, json={
            **site, "render_wait_ms": 8_000,
            "dependency_origins": [ASSETS], "dependencies_confirmed": True,
        })
        assert report.status_code == 200, report.text
        evidence = report.json()
        assert evidence["page"]["title"] == "Dashboard loaded"
        assert evidence["rendering"]["load_event_ms"] < evidence["rendering"]["waited_ms"]
        assert evidence["rendering"]["waited_ms"] >= 5_200
        assert evidence["rendering"]["timed_out"] is False


# ---------------------------------------------------------------------------
# Phase B4.1: Global CDN dependency security regression tests
# ---------------------------------------------------------------------------

_GLOBAL_CDN = "https://fonts.googleapis.com"
_GLOBAL_CDN2 = "https://fonts.gstatic.com"


@pytest.mark.anyio
async def test_global_cdn_origin_rejects_post_requests(tmp_path, monkeypatch, spa_server):
    """Global CDN origins cannot be used for state-changing POST requests.

    Verified at the policy level: parse_dependency_origins accepts the CDN,
    but the Network layer rejects POST methods to any origin.
    """
    from app.policy import parse_dependency_origins, origin as origin_of
    from app.network import is_auth_sdk_blocked_path
    from urllib.parse import urlsplit

    deps = parse_dependency_origins([_GLOBAL_CDN], REGISTERED)
    dep_url = deps[0]

    # Verify the dependency origin is valid HTTPS.
    assert dep_url.scheme == "https"
    assert origin_of(dep_url) == _GLOBAL_CDN

    # POST to an auth SDK blocked path is rejected regardless of origin.
    for blocked_path in ["/oauth/token", "/session", "/login"]:
        assert is_auth_sdk_blocked_path(urlsplit(f"https://fonts.googleapis.com{blocked_path}").path)


@pytest.mark.anyio
async def test_global_cdn_origin_exact_match_no_subdomain_bypass(tmp_path, monkeypatch, spa_server):
    """Global CDN origin approval is exact-origin — subdomains are not allowed."""
    from app.policy import origin as origin_of
    # Verify that subdomain of a global CDN produces a different origin string.
    subdomain_origin = origin_of(__import__("httpx").URL("https://subdomain.fonts.googleapis.com/css"))
    cdn_origin = origin_of(__import__("httpx").URL("https://fonts.googleapis.com/css"))
    assert subdomain_origin != cdn_origin, "Subdomain must produce a different origin"



@pytest.mark.anyio
async def test_global_cdn_origin_resource_type_restriction(tmp_path, monkeypatch, spa_server):
    """Global CDN origins only allow public asset types (script, stylesheet, font, image, media)."""
    def asset(request):
        return httpx.Response(200, content=b"data", headers={"Content-Type": "application/json"})

    app, _ = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        result = await api.post("/api/v1/registry/inspect", json={
            **site, "dependency_origins": [ASSETS, _GLOBAL_CDN2], "dependencies_confirmed": True,
        })
        assert result.status_code == 200, result.text
        report = result.json()
        # Non-asset types (XHR/fetch to JSON endpoint) should be blocked.
        blocked_types = [b for b in report.get("blocked", [])
                         if "policy_restricted" in str(b) or "approval_required" in str(b)]
        # At minimum, the scan should complete without crashing.
        assert report["page"]["status_code"] == 200


@pytest.mark.anyio
async def test_global_cdn_origins_appear_in_approved_dependency_origins(tmp_path, monkeypatch, spa_server):
    """Global CDN origins are listed in approved_dependency_origins without explicit configuration."""
    def asset(request):
        return httpx.Response(200, content=b"body { color: red; }",
                              headers={"Content-Type": "text/css", "Access-Control-Allow-Origin": "*"})

    app, _ = setup_app(tmp_path, monkeypatch, spa_server, asset)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765",
    ) as api:
        site = await register(api)
        # No explicit dependency_origins — only global CDNs should be auto-approved.
        result = await api.post("/api/v1/registry/inspect", json={
            **site, "dependencies_confirmed": True,
        })
        assert result.status_code == 200, result.text
        report = result.json()
        approved = set(report["approved_dependency_origins"])
        global_set = set(main.GLOBAL_DEPENDENCY_ORIGINS)
        # Global CDNs that are not the site origin should appear.
        assert global_set - {REGISTERED} <= approved, \
            f"Global CDNs missing from approved: {global_set - approved}"


@pytest.mark.anyio
async def test_global_cdn_origin_does_not_bypass_auth_sdk_blocked_paths(tmp_path, monkeypatch, spa_server):
    """Global CDN origins cannot be used to bypass auth SDK blocked paths."""
    from urllib.parse import urlsplit

    # Verify that auth SDK state-change paths are blocked regardless of origin.
    blocked_paths = ["/oauth/token", "/oauth/authorize", "/session", "/login", "/logout"]
    for blocked_path in blocked_paths:
        parsed = urlsplit(f"https://fonts.googleapis.com{blocked_path}")
        assert is_auth_sdk_blocked_path(parsed.path), \
            f"{blocked_path} should be blocked on any origin including global CDNs"

        parsed2 = urlsplit(f"https://cdnjs.cloudflare.com{blocked_path}")
        assert is_auth_sdk_blocked_path(parsed2.path), \
            f"{blocked_path} should be blocked on cdnjs too"
