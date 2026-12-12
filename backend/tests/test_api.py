"""Check the API boundary before any browser is launched."""

import asyncio

import httpx
import pytest

from app import main
from app.detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    Evidence,
    Severity,
    VerificationStatus,
)
from app.models import CrawlResult, NavigationGraph

pytestmark = pytest.mark.anyio
SCAN = "/api/v1/scan"
REGRESSION = "/api/v1/regression"
BODY = {"url": "https://site.invalid/", "permission_confirmed": True}


async def test_health_is_local_and_needs_no_configuration(client):
    response = await client.get("/health")
    assert response.json() == {"status": "ok"}
    assert (await client.get("/docs")).status_code == 404
    assert (await client.post(SCAN, json=BODY)).status_code == 403


async def test_remote_client_is_denied():
    transport = httpx.ASGITransport(app=main.create_app(), client=("192.0.2.1", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as api:
        response = await api.post(SCAN, json=BODY)
        assert response.status_code == 403
        assert response.json()["detail"] == "Local access only."


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Host": "untrusted.invalid"}, 403),
        ({"Origin": "http://localhost"}, 403),
        ({"Content-Type": "text/plain"}, 415),
        ({"Transfer-Encoding": "chunked"}, 411),
    ],
)
async def test_rejects_unsupported_clients(client, headers, status):
    assert (await client.post(SCAN, json=BODY, headers=headers)).status_code == status


async def test_body_limit_precedes_json_parsing(client):
    response = await client.post(
        SCAN, content=b"x" * 4097, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"url": BODY["url"]}, 422),
        ({**BODY, "permission_confirmed": False}, 403),
        ({**BODY, "permission_confirmed": 1}, 422),
        ({**BODY, "permission_confirmed": "true"}, 422),
        ({**BODY, "allowed_origins": ["https://site.invalid"]}, 422),
        ({**BODY, "url": "https://user:secret@site.invalid"}, 422),
        ({**BODY, "url": "https://site.invalid/" + "a" * 2048}, 422),
        ({**BODY, "url": "file:///tmp/secret"}, 422),
    ],
)
async def test_strict_permission_and_input_validation(client, body, status):
    response = await client.post(SCAN, json=body)
    assert response.status_code == status
    assert "secret" not in response.text


async def test_sliding_window_resets(client, monkeypatch):
    now = 100.0
    monkeypatch.setattr(main, "monotonic", lambda: now)
    for _ in range(main.SCANS_PER_MINUTE):
        assert (await client.post(SCAN, json=BODY)).status_code == 403
    assert (await client.post(SCAN, json=BODY)).status_code == 429
    now += 60
    assert (await client.post(SCAN, json=BODY)).status_code == 403


async def test_concurrent_scan_is_rejected_and_error_redacted(
    sites, fixture_client, monkeypatch
):
    started, finish = asyncio.Event(), asyncio.Event()

    async def unavailable(target):
        started.set()
        await finish.wait()
        raise main.BrowserError("private browser diagnostics")

    monkeypatch.setattr(main, "scan", unavailable)
    body = {**BODY, "url": sites[0].origin}
    first = asyncio.create_task(fixture_client.post(SCAN, json=body))
    try:
        await asyncio.wait_for(started.wait(), 2)
        assert (await fixture_client.post(SCAN, json=body)).status_code == 429
        assert (await fixture_client.get("/health")).status_code == 200
    finally:
        finish.set()
    response = await first
    assert response.status_code == 502
    assert "private" not in response.text
    assert (await fixture_client.post(SCAN, json=BODY)).status_code == 403


# --------------------------------------------------------------------------- #
# Phase 5 — the regression endpoint keeps the same local-only boundary
# --------------------------------------------------------------------------- #


async def test_regression_endpoint_is_local_only():
    transport = httpx.ASGITransport(app=main.create_app(), client=("192.0.2.1", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as api:
        response = await api.post(REGRESSION, json=BODY)
        assert response.status_code == 403
        assert response.json()["detail"] == "Local access only."


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"url": BODY["url"]}, 422),
        ({**BODY, "permission_confirmed": False}, 403),
        ({**BODY, "max_depth": main.MAX_DEPTH + 1}, 422),
        ({**BODY, "max_pages": 0}, 422),
        ({**BODY, "persona": "normal"}, 422),
    ],
)
async def test_regression_input_is_validated(client, body, status):
    response = await client.post(REGRESSION, json=body)
    assert response.status_code == status
    assert "secret" not in response.text


async def test_regression_returns_a_downloadable_suite_for_real_findings(
    sites, fixture_client, monkeypatch
):
    """The endpoint crawls, then turns the detected bugs into an export."""
    bug = BugFinding(
        fingerprint="0123456789abcdef0123",
        title="Uncaught JavaScript exception",
        description="The fixture throws while the page loads.",
        category=BugCategory.javascript_exception,
        severity=Severity.high,
        confidence=Confidence.high,
        verification=VerificationStatus.confirmed,
        url=sites[0].origin,
        persona="crawler",
        device="desktop",
        viewport={"width": 1440, "height": 900},
        evidence=[
            Evidence(kind="console", summary="Uncaught error", data={"message": "Error: boom"})
        ],
    )
    crawled = CrawlResult(
        start_url=sites[0].origin,
        graph=NavigationGraph(nodes=[], edges=[]),
        pages=[],
        findings=[],
        limits_reached=[],
        requests_used=0,
        response_bytes=0,
        bugs=[bug],
    )

    async def fake_crawl(target, *, max_depth, max_pages):
        assert target.url == sites[0].origin
        return crawled

    monkeypatch.setattr(main, "crawl", fake_crawl)
    response = await fixture_client.post(REGRESSION, json={**BODY, "url": sites[0].origin})
    assert response.status_code == 200

    suite = response.json()
    assert suite["target_url"] == sites[0].origin
    assert suite["generated"] == 1
    assert suite["unsupported"] == 0
    assert len(suite["tests"]) == 1
    test = suite["tests"][0]
    assert test["generation_status"] == "generated"
    assert test["bug_fingerprint"] == bug.fingerprint
    assert test["actions"] and test["assertions"]
    assert "@playwright/test" in suite["playwright_source"]
    assert "Error: boom" in suite["playwright_source"]
