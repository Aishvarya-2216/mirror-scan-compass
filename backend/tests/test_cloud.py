"""Private owner gateway and passive inspection. No external connections."""

import asyncio
import base64
import json
import socket
from datetime import datetime, timedelta, timezone

import pytest
from conftest import local_api

from app import main
from app.inspection import inspect_root
from app.policy import Policy, parse_url
from app.sites import AddSite, public_pins

ORIGIN = "https://project.example"
SITES = "/api/v1/sites"
PIN = "93.184.216.34"


@pytest.fixture
async def managed(monkeypatch, tmp_path):
    for name, value in {
        "CLOUD": "1",
        "SERVICE_TOKEN": "a" * 64,
        "OWNER": "owner",
        "STATE": str(tmp_path / "state"),
        "DYNAMIC_STATE": str(tmp_path / "dynamic.db"),
        "GRANTS": str(tmp_path / "grants"),
        "ALLOWED_ORIGINS": ORIGIN,
        "EGRESS_IPV4": PIN,
    }.items():
        monkeypatch.setenv("MIRROR_" + name, value)
    async with local_api() as api:
        api.headers["authorization"] = "Bearer " + "a" * 64
        yield api


def grant(tmp_path, row, **changes):
    data = dict(
        id=row["id"],
        owner="owner",
        origin=ORIGIN,
        reference="review-1",
        scope="passive-root",
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
    )
    (tmp_path / "grants").write_text(json.dumps([{**data, **changes}]))


@pytest.mark.anyio
async def test_cloud_auth(monkeypatch, managed):
    assert (await managed.get("/health")).status_code == 200
    for route in ["/scan", "/crawl", "/simulate", "/regression"]:
        assert (await managed.post("/api/v1" + route, json={})).status_code == 403
    assert (
        await managed.post(
            SITES + "/add", json={"origin": ORIGIN}, headers={"Origin": ORIGIN}
        )
    ).status_code == 403
    assert (
        await managed.get(SITES, headers={"Host": "other.example"})
    ).status_code == 403
    managed.headers.clear()
    for path in [SITES, "/api/v1/demo/fixtures"]:
        assert (await managed.get(path)).status_code == 401
    monkeypatch.delenv("MIRROR_SERVICE_TOKEN")
    with pytest.raises(ValueError):
        main.create_app()


@pytest.mark.anyio
async def test_cloud_registry_default_does_not_fall_back_to_temporary_storage(managed, monkeypatch):
    import sqlite3
    from pathlib import Path

    monkeypatch.delenv("MIRROR_DYNAMIC_STATE")

    def unavailable(path):
        assert path == Path("/state/dynamic-registry.db")
        raise sqlite3.OperationalError("persistent volume is unavailable")

    monkeypatch.setattr(main, "DynamicRegistry", unavailable)
    with pytest.raises(sqlite3.OperationalError, match="persistent volume"):
        main.create_app()


@pytest.mark.parametrize(
    "origin",
    [
        "http://project.example",
        "https://169.254.169.254",
        "https://user:pass@project.example",
        "https://project.example/path",
        "https://project.example?token=1",
        "https://project.example:8080",
        "https://localhost",
    ],
)
def test_origin_scope(origin):
    with pytest.raises(ValueError):
        AddSite(origin=origin)


@pytest.mark.parametrize(
    "pin",
    ["127.0.0.1", "10.0.0.1", "169.254.169.254", "168.63.129.16", "224.0.0.1", "::1"],
)
def test_egress_rejects_reserved(pin):
    with pytest.raises(ValueError):
        public_pins(pin)


@pytest.mark.anyio
async def test_registration_is_not_permission(managed, tmp_path, monkeypatch):
    async def no_dns(*args, **kwargs):
        pytest.fail("No DNS before approval")

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", no_dns)
    add = {"origin": ORIGIN}
    row = (await managed.post(SITES + "/add", json=add)).json()[0]
    assert row["status"] == "pending"
    assert (await managed.post(SITES + "/add", json=add)).status_code == 409
    key = {"id": row["id"]}
    assert (
        await managed.post(SITES + "/inspect", json={**key, "url": ORIGIN})
    ).status_code == 422
    assert (await managed.post(SITES + "/inspect", json=key)).status_code == 403
    for invalid in [
        {"owner": "other"},
        {"origin": "https://other.example"},
        {"scope": "active"},
        {"expires_at": "2024-01-01T00:00:00Z"},
    ]:
        grant(tmp_path, row, **invalid)
        assert (await managed.post(SITES + "/inspect", json=key)).status_code == 403
    grant(tmp_path, row)
    assert (await managed.get(SITES)).json()[0]["status"] == "approved"
    path = tmp_path / "grants"
    path.write_text(json.dumps(json.loads(path.read_text()) * 2))
    assert (await managed.post(SITES + "/inspect", json=key)).status_code == 403
    grant(tmp_path, row)
    assert (await managed.post(SITES + "/revoke", json=key)).json() == []
    assert (await managed.post(SITES + "/inspect", json=key)).status_code == 403
    assert (await managed.post(SITES + "/add", json=add)).json()[0][
        "status"
    ] == "pending"
    # Restart as another owner, the previous private list is invisible.
    monkeypatch.setenv("MIRROR_OWNER", "other")
    async with local_api() as other:
        assert (await other.get(SITES, headers=managed.headers)).json() == []


@pytest.mark.anyio
async def test_pins_rate_and_revocation_during_dns(managed, tmp_path, monkeypatch):
    row = (await managed.post(SITES + "/add", json={"origin": ORIGIN})).json()[0]
    key = {"id": row["id"]}
    addresses = [PIN, "169.254.169.254"]

    async def resolve(*args, **kwargs):
        if addresses == [PIN]:
            (tmp_path / "grants").unlink()
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in addresses
        ]

    async def no_browser(*args):
        pytest.fail("Browser must not launch")

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    monkeypatch.setattr(main, "inspect_root", no_browser)
    for attempt in range(main.SCANS_PER_MINUTE):
        grant(tmp_path, row)
        assert (await managed.post(SITES + "/inspect", json=key)).status_code == 403
        addresses = [PIN] if attempt == 1 else ["93.184.216.35"]
    grant(tmp_path, row)
    assert (await managed.post(SITES + "/inspect", json=key)).status_code == 429


@pytest.mark.anyio
async def test_inspect_is_passive(sites):
    allowed, forbidden = sites
    target = await Policy.from_env().approve(parse_url(allowed.origin + "/requests"))
    report = await inspect_root(target)
    assert report.page.status_code == 200
    assert base64.b64decode(report.screenshot_base64).startswith(b"\x89PNG")
    assert 0 < report.requests_used <= 40 and 0 < report.response_bytes <= 8388608
    assert not forbidden.hits and "/write" not in allowed.hits
    assert all(
        any(word in line for line in report.blocked)
        for word in ["Cross-origin", "redirects", "GET and HEAD"]
    )
    assert not any("WebSocket" in line for line in report.blocked)
    assert report.limitations
    assert all(bug.verification == "suspected" for bug in report.findings)


def test_manual_validation_scope_without_network():
    from validation.external import ROOT, reviewed_pin

    review = {
        "url": ROOT,
        "scope": "passive-root",
        "reference": "ticket",
        "ipv4": PIN,
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    }
    assert reviewed_pin(json.dumps(review), ROOT) == PIN
    with pytest.raises(ValueError):
        reviewed_pin(json.dumps(review), ORIGIN)
    for change in (
        {"url": ORIGIN},
        {"scope": "anything"},
        {"ipv4": "169.254.169.254"},
        {"expires_at": "2020-01-01T00:00:00Z"},
    ):
        with pytest.raises(ValueError):
            reviewed_pin(json.dumps({**review, **change}), ROOT)
