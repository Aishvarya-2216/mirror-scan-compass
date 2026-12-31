"""End-to-end checks using Playwright Chromium, FastAPI and the local fixture."""

import asyncio
import base64
import ipaddress
import struct

import httpx
import pytest
from playwright.async_api import Page

from app import main, network, scanner

pytestmark = pytest.mark.anyio


async def scan(client, url):
    return await client.post(
        "/api/v1/scan", json={"url": url, "permission_confirmed": True}
    )


async def test_observes_rendered_page(sites, fixture_client):
    approved, forbidden = sites
    origin = approved.origin
    response = await scan(fixture_client, origin + "/")
    assert response.status_code == 200, response.text[:200]
    result = response.json()
    assert result["url"] == origin + "/"
    assert result["title"] == "MIRROR local fixture"
    assert result["status_code"] == 200
    assert result["internal_links"] == [
        origin + "/?view=details",
        origin + "/?view=contact",
    ]
    assert result["javascript_errors"] == ["Intentional fixture error"]
    assert any(
        failure["url"] == origin + "/missing.png" and failure["status_code"] == 404
        for failure in result["failed_requests"]
    )
    assert 0 < result["load_duration_ms"] < 15000
    png = base64.b64decode(result["screenshot_base64"], validate=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", png[16:24]) == (1440, 900)
    assert set(approved.hits) == {"/", "/fixture.js", "/missing.png"}
    assert forbidden.hits == []


async def test_redirect_never_reaches_second_server(sites, fixture_client):
    approved, forbidden = sites
    response = await scan(fixture_client, approved.origin + "/redirect")
    assert response.status_code == 403
    assert "redirect" in response.json()["detail"]
    assert approved.hits == ["/redirect"]
    assert forbidden.hits == []


async def test_subrequests_are_filtered_and_failures_reported(sites, fixture_client):
    approved, forbidden = sites
    response = await scan(fixture_client, approved.origin + "/requests")
    assert response.status_code == 200, response.text[:200]
    failed = {item["url"] for item in response.json()["failed_requests"]}
    assert approved.origin + "/disconnect" in failed
    assert approved.origin + "/redirect" in failed
    assert forbidden.origin + "/image" in failed
    assert set(approved.hits) == {"/requests", "/redirect", "/disconnect"}
    assert forbidden.hits == []


async def test_main_http_error_keeps_real_status(sites, fixture_client):
    approved, _ = sites
    response = await scan(fixture_client, approved.origin + "/not-found")
    assert response.status_code == 200
    assert response.json()["status_code"] == 404


async def test_no_report_when_browser_has_no_document(sites, fixture_client):
    response = await scan(fixture_client, sites[0].origin + "/empty")
    assert response.status_code == 502
    assert "screenshot_base64" not in response.json()


async def test_busy_page_is_scanned_in_full_with_no_request_cap(
    sites, fixture_client, monkeypatch
):
    """Full scan: a busy page's network work is never cut off by a request cap."""
    monkeypatch.setattr(network, "MAX_REQUESTS", 5)
    approved, _ = sites
    response = await scan(fixture_client, approved.origin + "/busy")
    assert response.status_code == 200
    body = response.json()
    # The burst of subrequests no longer stops the scan; only the reported
    # result arrays stay bounded so one report cannot grow without limit.
    assert len(approved.hits) > 5
    assert len(body["internal_links"]) >= 100  # full scan: every link is reported, no 100-link cap
    assert len(body["javascript_errors"]) <= 50
    assert len(body["failed_requests"]) <= 50


async def test_cancel_during_stalled_screenshot_closes_browser_and_releases_slot(
    sites, fixture_client, monkeypatch
):
    pages = []

    async def stalled_screenshot(page, **kwargs):
        pages.append(page)
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(scanner, "capture_viewport", stalled_screenshot)
        task = asyncio.create_task(scan(fixture_client, sites[0].origin))
        while not pages:
            await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert pages[0].is_closed()
    assert not pages[0].context.browser.is_connected()
    assert (await scan(fixture_client, sites[0].origin)).status_code == 200


async def test_browser_pool_reuses_process_and_closes_it(monkeypatch):
    class FakeBrowser:
        closed = False

        def is_connected(self):
            return not self.closed

        async def close(self):
            self.closed = True

    class FakePlaywright:
        stopped = False

        async def stop(self):
            self.stopped = True

    browser = FakeBrowser()
    playwright = FakePlaywright()
    launches = []
    starts = []

    async def start(_timing):
        starts.append(True)
        return playwright

    async def launch(_playwright, _target, _timing):
        launches.append(True)
        return browser

    monkeypatch.setattr(scanner, "start_playwright", start)
    monkeypatch.setattr(scanner, "launch_browser", launch)
    target = scanner.Target(
        httpx.URL("http://127.0.0.1/"), ipaddress.IPv4Address("127.0.0.1")
    )

    async with scanner.browser_pool_lifecycle():
        async with scanner.browser_session(target) as first:
            async with scanner.browser_session(target) as second:
                assert first is second is browser
        assert starts == launches == [True]
        assert not browser.closed

    assert browser.closed
    assert playwright.stopped
