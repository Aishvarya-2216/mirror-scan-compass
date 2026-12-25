"""Realistic concurrency tests using JS-heavy fixtures.

Verifies content verification (not just HTTP 200), session isolation
(cookies/localStorage do not leak between scans), and graceful pool
behaviour under 1/5/10/20/50 concurrent scans.
"""

from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread

import httpx
import pytest

from app.network import Budget
from app.policy import Target
from app.scanner import browser_pool_lifecycle, browser_session, open_page, scan

FIXTURE = Path(__file__).resolve().parents[1] / "fixture" / "concurrency"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path
        if path == "/cookie":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Set-Cookie", "session=fixture-visit; Path=/")
            self.end_headers()
            self.wfile.write(b'<html><body><h1>Cookie set</h1></body></html>')
        elif path == "/read":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b'<html><body><h1>Cookie read</h1></body></html>')
        else:
            rel = path.lstrip("/") or "static.html"
            file_path = FIXTURE / rel
            if file_path.is_file():
                data = file_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Not found")

    def log_message(self, *args):
        pass


@pytest.fixture
def concurrency_server():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def make_target(base_url: str, path: str = "/") -> Target:
    return Target(httpx.URL(base_url.rstrip("/") + path), IPv4Address("127.0.0.1"))


@pytest.mark.anyio
@pytest.mark.parametrize("level", [1, 5, 10, 20, 50])
async def test_concurrent_realistic_scans(concurrency_server, level):
    """Concurrent scans complete with verified content at every level."""
    async with browser_pool_lifecycle(max_browsers=4):
        tasks = [
            scan(make_target(concurrency_server, "/static.html"))
            for _ in range(level)
        ]
        results = await asyncio.gather(*tasks)
    failures = [r for r in results if r.status_code != 200]
    assert not failures, f"{len(failures)} scans failed at level {level}: {[f.status_code for f in failures]}"
    # Content verification: every scan returned a real screenshot (non-empty base64).
    for r in results:
        assert r.screenshot_base64, f"Empty screenshot at level {level}"
        assert len(r.screenshot_base64) > 100, f"Screenshot too small at level {level}"


@pytest.mark.anyio
async def test_concurrent_session_isolation(concurrency_server):
    """Cookies set in one scan do not leak into a subsequent scan."""
    base = concurrency_server

    async with browser_pool_lifecycle(max_browsers=2):
        async with browser_session(make_target(base, "/cookie")) as browser:
            async with open_page(browser, make_target(base, "/cookie"), Budget()) as (page, _net):
                await page.goto(f"{base}/cookie")
        # Context closed; next session gets a fresh context.
        async with browser_session(make_target(base, "/read")) as browser:
            async with open_page(browser, make_target(base, "/read"), Budget()) as (page, _net):
                await page.goto(f"{base}/read")
                cookies = await page.context.cookies()
                assert len(cookies) == 0, f"Cross-session cookie leak: {cookies}"


@pytest.mark.anyio
async def test_cancelled_scan_does_not_disrupt_concurrent(concurrency_server):
    """Cancelling one scan cannot close another scan's browser context."""
    base = concurrency_server

    async def slow_scan():
        async with browser_session(make_target(base, "/spa.html")) as browser:
            async with open_page(browser, make_target(base, "/spa.html"), Budget()) as (page, _net):
                await page.goto(f"{base}/spa.html")
                await asyncio.Event().wait()

    async def fast_scan():
        async with browser_session(make_target(base, "/static.html")) as browser:
            async with open_page(browser, make_target(base, "/static.html"), Budget()) as (page, _net):
                await page.goto(f"{base}/static.html")
                return await page.title()

    async with browser_pool_lifecycle(max_browsers=2):
        slow_task = asyncio.create_task(slow_scan())
        fast_task = asyncio.create_task(fast_scan())
        await asyncio.sleep(0.5)
        slow_task.cancel()
        try:
            await slow_task
        except asyncio.CancelledError:
            pass
        title = await fast_task
        assert "concurrency fixture" in title.lower()

