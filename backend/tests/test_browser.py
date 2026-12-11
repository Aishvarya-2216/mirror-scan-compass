"""End-to-end checks using Playwright Chromium, FastAPI and the local fixture."""

import asyncio
import base64
import struct

import pytest
from playwright.async_api import Page

from app import main, network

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


async def test_busy_page_respects_network_and_result_limits(
    sites, fixture_client, monkeypatch
):
    monkeypatch.setattr(network, "MAX_REQUESTS", 5)
    approved, _ = sites
    response = await scan(fixture_client, approved.origin + "/busy")
    assert response.status_code == 200
    assert len(approved.hits) == 5
    assert len(response.json()["internal_links"]) == 100
    assert len(response.json()["javascript_errors"]) == 50
    assert len(response.json()["failed_requests"]) == 50


async def test_timeout_closes_real_browser_and_releases_slot(
    sites, fixture_client, monkeypatch
):
    pages = []

    async def stalled_screenshot(page, **kwargs):
        pages.append(page)
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(main, "SCAN_TIMEOUT_SECONDS", 4)
        patch.setattr(Page, "screenshot", stalled_screenshot)
        response = await scan(fixture_client, sites[0].origin)
    assert response.status_code == 504
    assert pages[0].is_closed()
    assert not pages[0].context.browser.is_connected()
    assert (await scan(fixture_client, sites[0].origin)).status_code == 200
