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
        return httpx.Response(200, headers={"Content-Type": "text/javascript", "Cache-Control": "max-age=90"},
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
    ("<main><svg width=64 height=64></svg>Loading InventoryHub...</main>", "incomplete", False),
    ("<main><h1>InventoryHub</h1><p>100%</p><p>Finalizing setup...</p></main>", "incomplete", False),
    ("<main><h1>InventoryHub</h1><div>52%</div><div>Connecting to the catalogue...</div></main>", "incomplete", False),
    ("<main><h1>Inventory utilisation</h1><p>52%</p><p>Current warehouse occupancy</p></main>", "rendered", True),
    ("<header><h1>InventoryHub</h1><nav><button>Dashboard</button></nav></header>"
     "<main><canvas width=900 height=500></canvas></main>", "incomplete", False),
    ("<header><nav><button>Dashboard</button></nav></header>"
     "<main><div style='opacity:0'><h1>Inventory ready</h1></div></main>", "incomplete", False),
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


@pytest.mark.anyio
async def test_chromium_reaches_a_large_valid_source_after_an_html_media_fallback():
    import re
    import struct

    from app.network import MEDIA_CHUNK_BYTES

    byte_count = 16 * 1024 * 1024
    wav_header = struct.pack(
        "<4sI4s4sIHHIIHH4sI", b"RIFF", byte_count + 36, b"WAVE", b"fmt ", 16, 1, 1,
        8000, 16000, 2, 16, b"data", byte_count,
    )
    observed_ranges = []

    class MediaSite(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                content = (
                    b"<!doctype html><html lang=en><title>Passive audio fixture</title><main>"
                    b"<h1>Playback catalogue</h1><audio controls preload=metadata>"
                    b'<source src="/fallback.wav" type="audio/wav">'
                    b'<source src="/large.wav" type="audio/wav"></audio></main>'
                )
                self.send_content(200, "text/html", content)
                return
            match = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
            if match is None:
                self.send_error(416)
                return
            start, end = map(int, match.groups())
            if self.path == "/fallback.wav":
                content = b"<html>Fallback route rather than a media file</html>"
                self.send_content(206, "text/html", content, f"bytes 0-{len(content)-1}/{len(content)}")
                return
            total = len(wav_header) + byte_count
            end = min(end, total - 1)
            observed_ranges.append((start, end))
            content = wav_header[start:end + 1]
            content += bytes(end + 1 - start - len(content))
            self.send_content(206, "audio/wav", content, f"bytes {start}-{end}/{total}")

        def send_content(self, status, mime, payload, content_range=None):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            if content_range:
                self.send_header("Content-Range", content_range)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), MediaSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        report = await inspect_root(
            target, adaptive_rendering=True, follow_redirects=True,
            budget=Budget(request_limit=40, byte_limit=8 * 1024**2), render_wait_ms=4500,
        )
        assert observed_ranges and all(end - start + 1 <= MEDIA_CHUNK_BYTES for start, end in observed_ranges)
        assert report.response_bytes < byte_count
        assert report.screenshot_base64 and report.page.title == "Passive audio fixture"
        assert any("did not return audio or video" in reason for reason in report.rendering.reasons)
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()


@pytest.mark.anyio
async def test_bounded_retry_recovers_static_transport_but_never_retries_post():
    calls = []

    async def respond(request):
        calls.append(request.method)
        if len(calls) == 1:
            raise httpx.ReadError("Control fixture interruption", request=request)
        return httpx.Response(200, stream=httpx.ByteStream(b"fixture script"))

    target = Target(httpx.URL("https://held-out.example"), IPv4Address("192.0.0.10"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        budget = Budget(request_limit=40)
        network = Network(target, client, budget, observe_dependencies=True)
        url = str(target.url.join("/app.js"))
        assert (await network.fetch_browser_asset("GET", url, resource_type="script"))[0] == 200
        assert calls == ["GET", "GET"] and budget.requests == 2
        assert budget.asset_retries == budget.asset_recoveries == 1
        with pytest.raises(Blocked, match="Only GET and HEAD") as blocked:
            await network.fetch_browser_asset("POST", url, resource_type="xhr")
        assert blocked.value.kind == "non_passive_method"
        assert calls == ["GET", "GET"]


@pytest.mark.anyio
@pytest.mark.parametrize(("failure", "calls_expected"), [(httpx.ReadError, 2), (httpx.ProxyError, 1), (None, 1)])
async def test_document_preflight_retries_interrupted_responses_but_not_proxy_refusal_or_rate_limit(
    failure, calls_expected,
):
    calls = []
    target = Target(httpx.URL("https://document.fixture.example/"), IPv4Address("192.0.0.10"))

    async def respond(request):
        calls.append((request.method, request.url))
        if failure is not None and len(calls) == 1:
            raise failure("Fixture interruption", request=request)
        return httpx.Response(200 if failure else 429, stream=httpx.ByteStream(b"document"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        budget = Budget(request_limit=40)
        network = Network(target, client, budget, observe_dependencies=True)
        if failure is httpx.ProxyError:
            with pytest.raises(httpx.ProxyError):
                await network.prepare_document()
        else:
            await network.prepare_document()
            assert network.initial_response and network.initial_response[0] == (200 if failure else 429)
        assert calls == [("GET", target.url.copy_with(host=str(target.address)))] * calls_expected
        assert budget.requests == calls_expected
        assert budget.document_retries == budget.document_recoveries == calls_expected - 1


@pytest.mark.anyio
async def test_animated_viewport_keeps_real_bounded_screenshot_evidence():
    import base64

    class CanvasSite(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html lang=en><title>Animated catalogue</title>
                <main><h1>Canvas catalogue</h1><canvas id="hero" width="900" height="500"></canvas></main>
                <script>
                  const ctx = document.getElementById('hero').getContext('2d');
                  function frame(t) {
                    ctx.fillStyle = t % 500 < 250 ? '#105070' : '#165477';
                    ctx.fillRect(0, 0, 900, 500);
                    requestAnimationFrame(frame);
                  }
                  requestAnimationFrame(frame);
                </script>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), CanvasSite)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        target = Target(httpx.URL(f"http://127.0.0.1:{server.server_port}/"), IPv4Address("127.0.0.1"))
        deadline = asyncio.get_running_loop().time() + 15
        timing = ScanTiming(deadline)
        report = await inspect_root(
            target, adaptive_rendering=True, follow_redirects=True, check_accessibility=True, timing=timing,
        )
        assert report.rendering and report.rendering.large_animated_surface
        assert report.rendering.status == "settled" and report.rendering.content_visible
        assert report.screenshot_media_type == "image/jpeg"
        assert base64.b64decode(report.screenshot_base64, validate=True).startswith(b"\xff\xd8\xff")
        assert report.accessibility and report.accessibility.status == "complete"
        assert any(entry.stage == "screenshot" and entry.outcome == "ok" for entry in timing.entries)
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
