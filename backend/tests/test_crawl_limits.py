"""Exercise the same API boundary and network budget across multiple pages."""

import asyncio
from pathlib import Path

import httpx
import pytest

from app import crawler, main, network
from app.policy import Blocked, Policy, parse_url

pytestmark = pytest.mark.anyio
CRAWL = "/api/v1/crawl"
SCAN = "/api/v1/scan"
FIXTURE = Path(__file__).resolve().parents[1] / "fixture" / "crawl"


def request_for(site):
    return {"url": site.origin + "/crawl/", "permission_confirmed": True}


@pytest.mark.parametrize(
    "option",
    [
        {"max_depth": -1},
        {"max_depth": 5},
        {"max_depth": "2"},
        {"max_depth": False},
        {"max_pages": 0},
        {"max_pages": 21},
        {"max_pages": 2.0},
        {"max_pages": True},
        {"permission_confirmed": "true"},
        {"max_requests": 500},
        {"allowed_origins": ["http://localhost"]},
        {"url": "http://user:secret@localhost"},
    ],
)
async def test_invalid_options_never_start_a_crawl(option, sites, fixture_client):
    site, _ = sites
    response = await fixture_client.post(CRAWL, json={**request_for(site), **option})
    assert response.status_code == 422
    assert "secret" not in response.text
    assert site.hits == []


async def test_local_only_and_permission_required(sites, fixture_client):
    site, forbidden = sites
    body = request_for(site)
    for headers in ({"Host": "other.invalid"}, {"Origin": site.origin}):
        response = await fixture_client.post(CRAWL, json=body, headers=headers)
        assert response.status_code == 403
    missing = await fixture_client.post(CRAWL, json={"url": site.origin})
    assert missing.status_code == 422
    denied = await fixture_client.post(
        CRAWL, json={**body, "permission_confirmed": False}
    )
    assert denied.status_code == 403
    wrong_port = await fixture_client.post(CRAWL, json=request_for(forbidden))
    assert wrong_port.status_code == 403
    assert site.hits == forbidden.hits == []


async def test_denied_by_default_and_rate_limit_shared(client):
    body = {"url": "http://127.0.0.1:8766/", "permission_confirmed": True}
    for i in range(main.SCANS_PER_MINUTE):
        response = await client.post(SCAN if i % 2 else CRAWL, json=body)
        assert response.status_code == 403
    assert (await client.post(CRAWL, json=body)).status_code == 429
    assert (await client.post(SCAN, json=body)).status_code == 429


async def test_seed_redirect_is_rejected(sites, fixture_client):
    site, forbidden = sites
    body = {**request_for(site), "url": site.origin + "/redirect"}
    response = await fixture_client.post(CRAWL, json=body)
    assert response.status_code == 403
    assert site.hits == ["/redirect"]
    assert forbidden.hits == []


async def test_single_approval_and_pinned_address(sites, fixture_client, monkeypatch):
    site, _ = sites
    approved, addresses = [], []
    approve, fetch = Policy.approve, network.Network.fetch

    async def record_approval(policy, url):
        target = await approve(policy, url)
        approved.append(target)
        return target

    async def record_address(gateway, method, raw_url, *args, **kwargs):
        addresses.append(gateway.target.address)
        return await fetch(gateway, method, raw_url, *args, **kwargs)

    monkeypatch.setattr(Policy, "approve", record_approval)
    monkeypatch.setattr(network.Network, "fetch", record_address)
    body = {**request_for(site), "max_depth": 4, "max_pages": 20}
    response = await fixture_client.post(CRAWL, json=body)
    assert response.status_code == 200, response.text
    assert len(approved) == 1
    assert len(addresses) == len(site.hits) == 8
    assert all(address is approved[0].address for address in addresses)


async def test_documents_and_assets_share_request_limit(
    sites, fixture_client, monkeypatch
):
    site, _ = sites
    monkeypatch.setattr(network, "MAX_REQUESTS", 3)
    response = await fixture_client.post(CRAWL, json=request_for(site))
    result = response.json()
    assert result["requests_used"] == 3
    assert site.hits == ["/crawl/", "/crawl/guide.html", "/crawl/missing.png"]
    assert len(result["pages"]) == 2
    assert result["limits_reached"] == ["requests"]
    assert result["graph"]["nodes"][2]["state"] == "limited"
    assert [issue["url"] for issue in result["findings"]] == [
        site.origin + "/crawl/missing.png"
    ]


@pytest.mark.parametrize("include_asset", [False, True])
async def test_documents_and_assets_share_byte_limit(
    sites, fixture_client, monkeypatch, include_asset
):
    site, _ = sites
    root_size = (FIXTURE / "index.html").stat().st_size
    guide_size = (FIXTURE / "guide.html").stat().st_size
    limit = root_size + guide_size + (5 if include_asset else -1)
    monkeypatch.setattr(network, "MAX_SCAN_BYTES", limit)
    response = await fixture_client.post(CRAWL, json=request_for(site))
    result = response.json()
    assert result["limits_reached"] == ["bytes"]
    assert root_size <= result["response_bytes"] <= limit
    assert all(issue["kind"] != "broken_link" for issue in result["findings"])
    if include_asset:
        assert site.hits == ["/crawl/", "/crawl/guide.html", "/crawl/missing.png"]
        assert len(result["pages"]) == 2
    else:
        assert site.hits == ["/crawl/", "/crawl/guide.html"]
        assert result["graph"]["nodes"][1]["state"] == "limited"
        assert result["findings"] == []
        assert len(result["pages"]) == 1


@pytest.mark.parametrize("limit", ["MAX_RESOURCE_BYTES", "MAX_SCAN_BYTES"])
async def test_streamed_bodies_without_content_length(sites, monkeypatch, limit):
    site, _ = sites
    target = await Policy.from_env().approve(parse_url(site.origin))
    monkeypatch.setattr(network, limit, 100)
    async with httpx.AsyncClient(trust_env=False) as client:
        gateway = network.Network(target, client)
        with pytest.raises(Blocked, match="byte limit"):
            await gateway.fetch("GET", site.origin + "/boundaries")
        assert site.hits == ["/boundaries"]


async def test_exact_byte_limit_stops_before_next_document(
    sites, fixture_client, monkeypatch
):
    site, _ = sites
    size = (FIXTURE / "index.html").stat().st_size
    monkeypatch.setattr(network, "MAX_SCAN_BYTES", size)
    response = await fixture_client.post(CRAWL, json=request_for(site))
    result = response.json()
    assert result["limits_reached"] == ["bytes"]
    assert result["response_bytes"] == size
    assert result["findings"] == []
    assert site.hits == ["/crawl/"]


async def test_deadline_and_scan_slot_cover_later_pages(
    sites, fixture_client, monkeypatch
):
    site, forbidden = sites
    pages = []
    second = asyncio.Event()
    observe = crawler.observe

    async def stall_second_page(page, network, **kwargs):
        pages.append(page)
        report = await observe(page, network, **kwargs)
        if len(pages) == 2:
            second.set()
            await asyncio.Event().wait()
        return report

    monkeypatch.setattr(main, "SCAN_TIMEOUT_SECONDS", 5)
    monkeypatch.setattr(crawler, "observe", stall_second_page)
    # A small page count keeps the page-aware budget near the base deadline while
    # still leaving room for a slow browser to start the second page, so a
    # stalled page surfaces as a 504 rather than an unbounded hang.
    crawl_body = {**request_for(site), "max_pages": 4}
    scan_body = request_for(site)
    active = asyncio.create_task(fixture_client.post(CRAWL, json=crawl_body))
    try:
        await asyncio.wait_for(second.wait(), 25)
        # The slot is held by the stalled crawl, so a concurrent scan is rate-limited.
        assert (await fixture_client.post(SCAN, json=scan_body)).status_code == 429
    finally:
        response = await asyncio.wait_for(active, 40)
    assert response.status_code == 504
    assert pages[0].is_closed()
    assert pages[0].context.browser is pages[1].context.browser
    assert pages[1].is_closed()
    assert not pages[1].context.browser.is_connected()
    assert (
        await fixture_client.post(SCAN, json=request_for(forbidden))
    ).status_code == 403


def test_crawl_budget_extra_is_page_aware_and_bounded():
    """The crawl deadline scales with pages up to a hard cap, not a flat value."""
    assert main.crawl_budget_extra(1) == 0.0
    assert main.crawl_budget_extra(2) == pytest.approx(2.0)
    assert main.crawl_budget_extra(6) == pytest.approx(10.0)
    assert main.crawl_budget_extra(11) == pytest.approx(20.0)  # cap boundary
    assert main.crawl_budget_extra(1000) == pytest.approx(20.0)  # bounded
