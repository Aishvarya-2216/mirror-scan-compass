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


async def test_crawl_scans_every_page_without_a_request_limit(
    sites, fixture_client, monkeypatch
):
    """Full scan: a low request budget never stops the crawl early."""
    site, _ = sites
    monkeypatch.setattr(network, "MAX_REQUESTS", 3)
    response = await fixture_client.post(CRAWL, json=request_for(site))
    result = response.json()
    assert response.status_code == 200, response.text
    assert "requests" not in result["limits_reached"]
    assert all(node["state"] != "limited" for node in result["graph"]["nodes"])
    assert result["pages"][0]["url"] == site.origin + "/crawl/"


async def test_crawl_scans_every_page_without_a_byte_limit(
    sites, fixture_client, monkeypatch
):
    """Full scan: a low aggregate byte cap never truncates the crawl."""
    site, _ = sites
    root_size = (FIXTURE / "index.html").stat().st_size
    monkeypatch.setattr(network, "MAX_SCAN_BYTES", root_size + 5)
    response = await fixture_client.post(CRAWL, json=request_for(site))
    result = response.json()
    assert "bytes" not in result["limits_reached"]
    assert len(result["pages"]) >= 1


async def test_crawl_has_no_deadline(sites, fixture_client, monkeypatch):
    """Full scan: no wall-clock deadline aborts a slow later page."""
    site, forbidden = sites
    pages = []
    second = asyncio.Event()
    observe = crawler.observe

    async def release_second_page(page, network, **kwargs):
        pages.append(page)
        report = await observe(page, network, **kwargs)
        if len(pages) == 2:
            second.set()
        return report

    monkeypatch.setattr(crawler, "observe", release_second_page)
    assert not hasattr(main, "SCAN_TIMEOUT_SECONDS")
    assert not hasattr(main, "crawl_budget_extra")
    body = {**request_for(site), "max_pages": 4}
    active = asyncio.create_task(fixture_client.post(CRAWL, json=body))
    try:
        await asyncio.wait_for(second.wait(), 25)
        # The slot is held by the running crawl, so a concurrent scan is rate-limited.
        assert (await fixture_client.post(SCAN, json=request_for(site))).status_code == 429
    finally:
        response = await asyncio.wait_for(active, 60)
    assert response.status_code == 200, response.text
    assert len(pages) == 6  # every page was crawled, not truncated at a page cap or deadline
    assert (await fixture_client.post(SCAN, json=request_for(forbidden))).status_code == 403
