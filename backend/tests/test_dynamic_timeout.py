"""Dynamic full-scan timing tests with a real Chromium renderer and controlled HTML."""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread
from time import sleep

import httpx
import pytest

from app import main
from app.policy import Policy, Target


@pytest.fixture
def catalog():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<!doctype html><title>Catalog</title><main><h1>Catalog</h1></main>"
            if self.path == "/heavy":
                body += b'<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">'
                body += b"<span>Catalog item</span>" * 1800
            if self.path == "/routes":
                body += b'<a href="/slow-route">Slow route</a><a href="/fast">Fast route</a>'
            if self.path == "/slow-route":
                sleep(7)
            if self.path.startswith("/stall"):
                body += b"""<progress></progress><script>
                setTimeout(() => {
                    const until = performance.now() + 16000;
                    while (performance.now() < until) {}
                }, 2200);
                </script>"""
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

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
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
async def test_renderer_stall_keeps_http_evidence_and_releases_browser_slot(catalog, tmp_path, monkeypatch, capsys):
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        request = await register(api, "/stall?search=private-fixture-value")
        stalled = await api.post("/api/v1/registry/inspect", json=request)
        assert stalled.status_code == 200, stalled.text
        report = stalled.json()
        assert report["page"]["status_code"] == 200
        assert report["rendering"]["status"] == "incomplete"
        assert report["coverage"]["complete"] is False
        # Full scans have no wall-clock "time" limit: a stalled stage is bounded
        # per-stage, not by aborting the whole scan.
        assert "time" not in report["coverage"]["limits"]
        timings = {item["stage"]: item["outcome"] for item in report["timings"]}
        assert timings["page_metadata"] == "timeout"
        assert timings["browser_close"] == timings["playwright_stop"] == "ok"
        next_scan = await api.post("/api/v1/registry/inspect", json=await register(api, "/fast"))
        assert next_scan.status_code == 200 and next_scan.json()["screenshot_base64"]
    lines = capsys.readouterr().out
    assert "catalog.example" not in lines and "private-fixture-value" not in lines
    traces = [json.loads(line.split(" ", 1)[1]) for line in lines.splitlines() if line.startswith("dynamic_scan_timing ")]
    assert [trace["outcome"] for trace in traces] == ["partial", "complete"]


@pytest.mark.anyio
async def test_dns_stage_timeout_does_not_occupy_the_next_scan(catalog, tmp_path, monkeypatch, capsys):
    import app.main as main_mod

    app = configure(tmp_path, monkeypatch, catalog)
    original = Policy.approve_dynamic
    released = asyncio.Event()

    async def slow(self, url, **kwargs):
        if url.path == "/slow-dns":
            try:
                await asyncio.Future()
            finally:
                released.set()
        return await original(self, url, **kwargs)

    monkeypatch.setattr(Policy, "approve_dynamic", slow)
    # Full scan: there is no whole-scan wall-clock deadline any more.
    assert not hasattr(main_mod, "SCAN_TIMEOUT_SECONDS")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        # The DNS stage keeps its own per-stage timeout, so a stalled lookup
        # still returns instead of hanging the whole scan.
        result = await api.post("/api/v1/registry/inspect", json=await register(api, "/slow-dns"))
        assert result.status_code == 504 and result.json()["detail"] == "Scan timed out during target dns."
        assert released.is_set()
        again = await api.post("/api/v1/registry/inspect", json=await register(api, "/fast"))
        assert again.status_code == 200
    assert '"stage":"target_dns"' in capsys.readouterr().out


@pytest.mark.anyio
async def test_cancel_during_stalled_browser_operation_cleans_up(catalog, tmp_path, monkeypatch, capsys):
    from playwright.async_api import Page

    app = configure(tmp_path, monkeypatch, catalog)
    capturing = asyncio.Event()
    from app.scanner import LINKS_SCRIPT
    original = Page.evaluate

    async def evaluate(page, expression, arg=None):
        if expression == LINKS_SCRIPT:
            capturing.set()
        return await original(page, expression, arg)

    monkeypatch.setattr(Page, "evaluate", evaluate)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        slow = await register(api, "/stall")
        task = asyncio.create_task(api.post("/api/v1/registry/inspect", json=slow))
        await asyncio.wait_for(capturing.wait(), 12)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        recovered = await api.post("/api/v1/registry/inspect", json=await register(api, "/fast"))
        assert recovered.status_code == 200 and recovered.json()["screenshot_base64"]
    traces = [
        json.loads(line.split(" ", 1)[1])
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("dynamic_scan_timing ")
    ]
    assert traces[0]["outcome"] == "cancelled"
    assert any(
        item["stage"] == "playwright_stop" and item["outcome"] == "ok"
        for item in traces[0]["stages"]
    )


@pytest.mark.anyio
async def test_commit_timeout_returns_validated_http_response(catalog, tmp_path, monkeypatch):
    from playwright.async_api import Page

    app = configure(tmp_path, monkeypatch, catalog)

    async def never_commits(*args, **kwargs):
        await asyncio.Future()

    monkeypatch.setattr(Page, "goto", never_commits)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        response = await api.post("/api/v1/registry/inspect", json=await register(api, "/fast"))
    assert response.status_code == 200
    report = response.json()
    assert report["page"]["status_code"] == 200 and report["page"]["title"] == ""
    assert report["rendering"]["load_event_ms"] is None and not report["screenshot_base64"]
    assert not report["coverage"]["complete"]
    assert "Chromium did not commit" in report["rendering"]["reasons"][0]
    assert any(
        item["stage"] == "document_commit" and item["outcome"] == "timeout"
        for item in report["timings"]
    )


@pytest.mark.anyio
async def test_adaptive_capture_uses_compositor_and_audits_larger_page(catalog, tmp_path, monkeypatch):
    from playwright.async_api import CDPSession, Page
    from app.scanner import LINKS_SCRIPT

    original_evaluate = Page.evaluate
    original_send = CDPSession.send

    async def delayed_metadata(page, expression, arg=None):
        if expression == LINKS_SCRIPT:
            await asyncio.sleep(0.75)
        return await original_evaluate(page, expression, arg)

    async def delayed_cdp(session, method, params=None):
        if method == "Page.captureScreenshot":
            await asyncio.sleep(1.5)
        if method == "Runtime.evaluate" and "await axe.run(" in (params or {}).get("expression", ""):
            await asyncio.sleep(2.05)
        return await original_send(session, method, params)

    async def reject_font_wait(*args, **kwargs):
        pytest.fail("Dynamic screenshot must use the compositor.")

    monkeypatch.setattr(Page, "evaluate", delayed_metadata)
    monkeypatch.setattr(Page, "screenshot", reject_font_wait)
    monkeypatch.setattr(CDPSession, "send", delayed_cdp)
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        body = await register(api, "/heavy")
        result = await api.post("/api/v1/registry/inspect", json={**body, "check_accessibility": True})
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["page"]["title"] == "Catalog"
    assert report["screenshot_base64"]
    assert report["accessibility"]["status"] == "complete", report["accessibility"]
    assert any(rule["rule"] == "image-alt" for rule in report["accessibility"]["violations"])
    evidence = {entry["stage"]: entry for entry in report["timings"]}
    for name, old_limit in [("page_metadata", 650), ("screenshot", 1400), ("accessibility", 2000)]:
        assert evidence[name]["outcome"] == "ok" and evidence[name]["elapsed_ms"] > old_limit


@pytest.mark.anyio
async def test_route_deadline_does_not_starve_the_next_route(catalog, tmp_path, monkeypatch):
    app = configure(tmp_path, monkeypatch, catalog)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
        body = await register(api, "/routes")
        result = await api.post("/api/v1/registry/inspect", json={**body, "max_pages": 3, "max_depth": 1})
    assert result.status_code == 200, result.text
    report = result.json()
    states = [(httpx.URL(node["url"]).path, node["state"]) for node in report["graph"]["nodes"]]
    assert states == [("/routes", "scanned"), ("/slow-route", "failed"), ("/fast", "scanned")]
    assert report["routes"][0]["screenshot_jpeg"]
    # The slow route failed and the scan stays incomplete for honest reporting,
    # but there is no wall-clock deadline that starves the next route.
    assert "time" not in report["coverage"]["limits"]
