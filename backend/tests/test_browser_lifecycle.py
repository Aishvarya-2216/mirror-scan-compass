"""Regression guards for browser lifecycle, context isolation and pool reuse."""

from __future__ import annotations

import asyncio
from ipaddress import IPv4Address

import httpx
import pytest

from app.network import Budget
from app.policy import Target
from app.scanner import (
    browser_pool_lifecycle,
    browser_session,
    open_page,
)
from app.scan_timing import ScanTiming


@pytest.fixture
def local_server():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow":
                import time
                time.sleep(5)
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body>Slow</body></html>")
            elif self.path == "/cookie":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "session=first-visit; Path=/")
                self.end_headers()
                self.wfile.write(b"<html><body>Cookie set</body></html>")
            elif self.path == "/read":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body>Cookie read</body></html>")
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body>Hello</body></html>")

        def log_message(self, *_):
            pass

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


from ipaddress import IPv4Address  # noqa: E402


@pytest.mark.anyio
async def test_pooled_browser_reused_across_sessions(local_server):
    """The same Chromium process is reused across sessions under the pool."""
    async with browser_pool_lifecycle():
        async with browser_session(make_target(local_server)) as browser1:
            pass
        async with browser_session(make_target(local_server)) as browser2:
            pass
    # Re-entering the pool returns the same browser process
    async with browser_pool_lifecycle():
        async with browser_session(make_target(local_server)) as b1:
            pass
        async with browser_session(make_target(local_server)) as b2:
            assert b1 is b2, "Browser pool should return the same Chromium process"


@pytest.mark.anyio
async def test_cross_session_context_isolation(local_server):
    """Cookies set in one session must not leak into the next."""
    port = local_server.rsplit(":", 1)[-1]
    base = f"http://127.0.0.1:{port}"

    async with browser_pool_lifecycle():
        async with browser_session(make_target(base, "/cookie")) as browser:
            async with open_page(browser, make_target(base, "/cookie"), Budget()) as (page, _network):
                await page.goto(f"{base}/cookie")

        async with browser_session(make_target(base, "/read")) as browser:
            async with open_page(browser, make_target(base, "/read"), Budget()) as (page, _network):
                await page.goto(f"{base}/read")
                cookies = await page.context.cookies()
                assert len(cookies) == 0, f"Cross-session cookie leak: {cookies}"


@pytest.mark.anyio
async def test_contexts_closed_after_session(local_server):
    """No leaked browser contexts after a session ends."""
    port = local_server.rsplit(":", 1)[-1]
    base = f"http://127.0.0.1:{port}"

    async with browser_pool_lifecycle():
        async with browser_session(make_target(base)) as browser:
            async with open_page(browser, make_target(base), Budget()) as (page, _network):
                await page.goto(f"{base}/")
        contexts = browser.contexts
        assert len(contexts) == 0, f"Leaked contexts after session: {len(contexts)}"


@pytest.mark.anyio
async def test_browser_close_timing_recorded(local_server):
    """browser_close timing stage is recorded for successful scans."""
    port = local_server.rsplit(":", 1)[-1]
    base = f"http://127.0.0.1:{port}"

    async with browser_pool_lifecycle():
        timing = ScanTiming(hard_deadline=asyncio.get_running_loop().time() + 30)
        async with browser_session(make_target(base), timing=timing) as browser:
            async with open_page(browser, make_target(base), Budget()) as (page, _network):
                await page.goto(f"{base}/")

        stages = {e.stage: e.outcome for e in timing.entries}
        assert "browser_close" in stages, f"browser_close timing missing: {stages}"
        assert stages["browser_close"] == "ok", f"browser_close not ok: {stages}"


@pytest.mark.anyio
async def test_cancelled_scan_does_not_affect_concurrent_scan(local_server):
    """Cancelling one shared-browser lease must not close the other scan."""
    port = local_server.rsplit(":", 1)[-1]
    base = f"http://127.0.0.1:{port}"

    async with browser_pool_lifecycle():
        async def slow_scan():
            async with browser_session(make_target(base, "/slow"), timing=None) as browser:
                async with open_page(browser, make_target(base, "/slow"), Budget()) as (page, _network):
                    await page.goto(f"{base}/slow", timeout=10000)
                return browser

        async def fast_scan():
            async with browser_session(make_target(base), timing=None) as browser:
                async with open_page(browser, make_target(base), Budget()) as (page, _network):
                    await page.goto(f"{base}/")
                return browser

        fast_task = asyncio.create_task(fast_scan())
        await asyncio.sleep(0.5)
        slow_task = asyncio.create_task(slow_scan())
        await asyncio.sleep(0.5)
        slow_task.cancel()
        try:
            await slow_task
        except asyncio.CancelledError:
            pass
        fast_browser = await fast_task
        assert fast_browser.is_connected(), "Cancelled scan closed the shared browser"
        async with open_page(fast_browser, make_target(base), Budget()) as (page, _network):
            await page.goto(f"{base}/read")
            assert await page.title() == ""

        from app.scanner import _browser_pool
        browsers = [b for group in _browser_pool._browsers.values() for b in group]
        assert any(b.is_connected() for b in browsers)


@pytest.mark.anyio
async def test_cancelled_scan_closes_contexts(local_server):
    """Cancelled scans do not leave contexts open."""
    port = local_server.rsplit(":", 1)[-1]
    base = f"http://127.0.0.1:{port}"

    async with browser_pool_lifecycle():
        timing = ScanTiming(hard_deadline=asyncio.get_running_loop().time() + 30)

        async def run_and_cancel():
            async with browser_session(make_target(base), timing=timing) as browser:
                async with open_page(browser, make_target(base), Budget()) as (page, _network):
                    await page.goto(f"{base}/")
                    await asyncio.sleep(10)

        task = asyncio.create_task(run_and_cancel())
        await asyncio.sleep(0.5)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        from app.scanner import _browser_pool
        if _browser_pool is not None:
            browsers = [b for group in _browser_pool._browsers.values() for b in group]
            if browsers:
                contexts = browsers[0].contexts
                open_contexts = [c for c in contexts if not c.is_closed()]
                assert len(open_contexts) == 0, f"Leaked contexts after cancel: {len(open_contexts)}"
