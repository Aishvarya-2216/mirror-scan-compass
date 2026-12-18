"""Held-out cases for passive compatibility and scope-preserving budgets."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread

import httpx
import pytest

from app.inspection import inspect_root
from app.network import Budget, Network
from app.policy import Blocked, Target
from app.scan_timing import ScanTiming


@pytest.mark.anyio
async def test_local_denials_do_not_starve_approved_rendering_and_cache_is_scoped():
    calls = []

    async def respond(request):
        calls.append(request.url.path)
        return httpx.Response(200, headers={"Content-Type": "text/javascript", "Cache-Control": "public, max-age=90"},
                              stream=httpx.ByteStream(b"// fixture"))

    origin = "https://held-out.example"
    target = Target(httpx.URL(origin), IPv4Address("192.0.0.10"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        network = Network(target, client, Budget(request_limit=40, byte_limit=8 * 1024**2),
                          observe_dependencies=True)
        for index in range(60):
            with pytest.raises(Blocked, match="not approved"):
                await network.fetch("GET", f"https://unapproved.fixture.example/{index}.js", resource_type="script")
        await network.fetch("GET", origin + "/app.js", resource_type="script")
        await network.fetch("GET", origin + "/app.js", resource_type="script")
        assert calls == ["/app.js"]
        assert network.budget.requests == network.budget.cache_hits == 1
        assert network.budget.intercepts == 62


@pytest.mark.anyio
async def test_media_only_delivers_a_valid_bounded_range():
    observed = []

    async def respond(request):
        observed.append(request.headers.get("range"))
        if request.url.path.endswith("fallback.mp4"):
            return httpx.Response(200, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"SPA fallback"))
        return httpx.Response(
            206, headers={"Content-Type": "video/mp4", "Content-Range": "bytes 0-4/50000000"},
            stream=httpx.ByteStream(b"media"),
        )

    url = "https://media-held-out.example/large.mp4"
    target = Target(httpx.URL(url), IPv4Address("192.0.0.10"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        network = Network(target, client, Budget(request_limit=40, byte_limit=8 * 1024**2))
        with pytest.raises(Blocked, match="did not return audio or video"):
            await network.fetch("GET", url.replace("large.mp4", "fallback.mp4"),
                                resource_type="media", media_range="bytes=0-")
        assert network.media_chunks == 0
        status, headers, body = await network.fetch("GET", url, resource_type="media", media_range="bytes=0-")
        assert observed == ["bytes=0-524287", "bytes=0-524287"]
        assert status == 206 and headers["content-range"] == "bytes 0-4/50000000"
        assert body == b"media" and network.budget.bytes_read == 5
        with pytest.raises(Blocked, match="valid bounded range"):
            await network.fetch("GET", url, resource_type="media", media_range="bytes=200-")
        with pytest.raises(Blocked, match="one explicit"):
            await network.fetch("GET", url, resource_type="media", media_range="bytes=0-4,9-10")


@pytest.mark.anyio
@pytest.mark.parametrize(("fixture", "disposition", "settled"), [
    ("<h1>Sign in to continue</h1><label>Password<input type=password></label>", "authentication_required", False),
    ("<main class=splash-screen style='height:100vh'>Preparing your application</main>", "incomplete", False),
    ("<main id=app aria-busy=true>Loading</main><script>setTimeout(() => {"
     "const app = document.querySelector('#app'); app.removeAttribute('aria-busy');"
     "app.innerHTML = '<h1>Inventory ready</h1><p>Visible application content</p>'; }, 550);</script>",
     "rendered", True),
    ("<main><h1>Inventory ready</h1><button id=missing type=button></button></main>", "rendered", True),
    ("<main><h1>Inventory ready</h1><button id=background></button>"
     "<dialog id=dialog><h2>Confirm display options</h2><button>Close</button></dialog>"
     "<script>document.querySelector('#dialog').showModal();</script></main>",
     "rendered", True),
])
async def test_visible_application_content_and_modal_semantics(fixture, disposition, settled):
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = ('<!doctype html><html lang=en><title>Held-out application</title>' + fixture).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        deadline = asyncio.get_running_loop().time() + 15
        timing = ScanTiming(deadline)
        report = await inspect_root(target, adaptive_rendering=True, follow_redirects=True,
                                    render_wait_ms=4500 if settled else 1200, check_accessibility=True, timing=timing)
        assert report.page.status_code == 200 and report.screenshot_base64
        assert report.rendering and report.rendering.disposition == disposition
        assert (report.rendering.status == "settled") is settled
        if "id=background" in fixture:
            assert all(finding.category != "missing_accessible_name" for finding in report.findings)
        if "id=missing" in fixture:
            finding = next(finding for finding in report.findings if finding.category == "missing_accessible_name")
            assert finding.verification == "confirmed"
            assert any(evidence.data.get("revalidated") is True for evidence in finding.evidence)
            assert any(item.stage == "control_revalidation" and item.outcome == "ok" for item in timing.entries)
            assert report.accessibility and report.accessibility.status == "complete"
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
