"""Simulation must inherit scanner safety and grant no actions to lookalikes."""

import asyncio
import json

import httpx
import pytest

from app import main, network
from app.personas import controls
from app.personas.behaviors import Normal
from app.policy import Blocked, Policy

pytestmark = pytest.mark.anyio
SIMULATE = "/api/v1/simulate"


def body(site, **options):
    return {
        "url": site.origin + "/personas/",
        "permission_confirmed": True,
        "persona": "normal",
        **options,
    }


@pytest.mark.parametrize(
    "option",
    [
        {"max_actions": 0},
        {"max_actions": 21},
        {"max_actions": True},
        {"max_actions": "5"},
        {"seed": -1},
        {"seed": 2**32},
        {"seed": 0.0},
        {"persona": "custom"},
        {"permission_confirmed": "true"},
        {"selector": "#pay"},
        {"latency_ms": 1},
        {"allowed_origins": ["http://127.0.0.1"]},
        {"url": "http://user:secret@localhost/"},
    ],
)
async def test_no_client_defined_actions_or_policy(sites, fixture_client, option):
    site, _ = sites
    response = await fixture_client.post(SIMULATE, json=body(site, **option))
    assert response.status_code == 422
    assert "secret" not in response.text
    assert site.hits == []


async def test_permission_exact_port_and_local_only(sites, fixture_client):
    site, forbidden = sites
    for payload in (body(site, permission_confirmed=False), body(forbidden)):
        assert (await fixture_client.post(SIMULATE, json=payload)).status_code == 403
    for headers in ({"Origin": site.origin}, {"Host": "unknown.invalid"}):
        response = await fixture_client.post(SIMULATE, json=body(site), headers=headers)
        assert response.status_code == 403
    assert site.hits == forbidden.hits == []


async def test_redirect_denied_and_browser_subrequests_still_filtered(
    sites, fixture_client
):
    site, forbidden = sites
    redirect = body(site, url=site.origin + "/redirect")
    assert (await fixture_client.post(SIMULATE, json=redirect)).status_code == 403
    response = await fixture_client.post(
        SIMULATE, json=body(site, url=site.origin + "/requests")
    )
    assert response.status_code == 200
    assert {f["kind"] for f in response.json()["findings"]} >= {
        "blocked_request",
        "network_error",
    }
    assert sorted(site.hits) == ["/disconnect", "/redirect", "/redirect", "/requests"]
    assert forbidden.hits == []


async def test_same_path_and_control_ids_without_trusted_contents_are_passive(
    sites, fixture_client, monkeypatch, tmp_path
):
    # Simulate a different copy on the approved port with all the same IDs.
    trusted = tmp_path / "reviewed.html"
    trusted.write_bytes(controls.FIXTURE.read_bytes() + b"<!-- reviewed revision -->")
    monkeypatch.setattr(controls, "FIXTURE", trusted)
    site, _ = sites
    for name in ("normal", "confused", "keyboard", "mobile"):
        response = await fixture_client.post(SIMULATE, json=body(site, persona=name))
        assert response.status_code == 200
        result = response.json()
        assert result["pages"][0]["controls"]
        assert result["pages"][0]["mode"] == "inspection_only"
        assert all(c["permission"] is None for c in result["pages"][0]["controls"])
        assert {a["kind"] for a in result["actions"]} <= {"open", "inspect"}
    assert site.hits == ["/personas/"] * 4


async def test_action_gate_and_post_load_network_reject_unsafe_operations(
    sites, fixture_client, monkeypatch
):
    site, forbidden = sites

    async def attempt_unsafe(self, session):
        for control in session.controls:
            if (
                control.id in {"buy", "pay", "remove", "download"}
                or control.type == "submit"
            ):
                with pytest.raises(Blocked):
                    await session.activate(control)
                with pytest.raises(Blocked):
                    await session.fill_email(control, "ignored")
            if control.href and control.href.endswith("/forbidden"):
                with pytest.raises(Blocked):
                    session.follow(control)
        # A click handler must not be able to send arbitrary GETs, even to
        # the approved origin, or POST data to a permitted resource.
        await session.page.evaluate(
            """other => Promise.allSettled([
                fetch('/forbidden'),
                fetch('preview.json', {method:'POST'}),
                fetch('preview.json?write=true'),
                fetch(other + '/forbidden')
            ]).then(() => null)""",
            forbidden.origin,
        )

    monkeypatch.setattr(Normal, "run", attempt_unsafe)
    response = await fixture_client.post(SIMULATE, json=body(site))
    result = response.json()
    assert [a["kind"] for a in result["actions"]] == ["open"]
    assert result["pages"][0]["observation"]["javascript_errors"] == []
    assert len(result["findings"]) == 4
    assert {issue["kind"] for issue in result["findings"]} == {"blocked_request"}
    assert result["requests_used"] == 5
    assert site.hits == ["/personas/"]
    assert forbidden.hits == []


async def test_navigation_uses_one_approval_and_original_pinned_address(
    sites, fixture_client, monkeypatch
):
    site, _ = sites
    approved, addresses = [], []
    approve, fetch = Policy.approve, network.Network.fetch

    async def trace_approval(policy, url):
        target = await approve(policy, url)
        approved.append(target)
        return target

    async def trace_fetch(gateway, method, url, *args, **kwargs):
        addresses.append(gateway.target.address)
        return await fetch(gateway, method, url, *args, **kwargs)

    monkeypatch.setattr(Policy, "approve", trace_approval)
    monkeypatch.setattr(network.Network, "fetch", trace_fetch)
    response = await fixture_client.post(SIMULATE, json=body(site))
    assert response.status_code == 200
    assert len(approved) == 1
    assert len(addresses) == len(site.hits) == 2
    assert all(ip is approved[0].address for ip in addresses)


@pytest.mark.parametrize("limit", ["requests", "bytes"])
async def test_follow_up_cannot_reset_shared_network_limits(
    sites, fixture_client, monkeypatch, limit
):
    site, _ = sites
    size = controls.FIXTURE.stat().st_size
    if limit == "requests":
        monkeypatch.setattr(network, "MAX_REQUESTS", 1)
    else:
        monkeypatch.setattr(network, "MAX_SCAN_BYTES", size + 1)
    response = await fixture_client.post(SIMULATE, json=body(site))
    result = response.json()
    assert result["limits_reached"] == [limit]
    assert len(result["pages"]) == 1
    assert result["response_bytes"] == size
    assert (
        len(site.hits) == result["requests_used"] == (1 if limit == "requests" else 2)
    )


@pytest.mark.parametrize("reason", ["timeout", "disconnect", "cancel"])
async def test_interrupted_run_closes_chromium_and_releases_shared_slot(
    sites, monkeypatch, reason
):
    site, forbidden = sites
    running = asyncio.Event()
    pages = []

    async def stall(self, session):
        pages.append(session.page)
        running.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(Normal, "run", stall)
    if reason == "timeout":
        monkeypatch.setattr(main, "SCAN_TIMEOUT_SECONDS", 4)
    app = main.create_app()
    payload = json.dumps(body(site)).encode()
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": SIMULATE,
        "query_string": b"",
        "client": ("127.0.0.1", 1234),
        "headers": [
            (b"host", b"localhost"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
        ],
    }
    messages = asyncio.Queue()
    messages.put_nowait({"type": "http.request", "body": payload})
    statuses = []

    async def send(message):
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    active = asyncio.create_task(app(scope, messages.get, send))
    try:
        await asyncio.wait_for(running.wait(), 5)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as api:
            other = {"url": forbidden.origin, "permission_confirmed": True}
            assert (await api.post("/api/v1/scan", json=other)).status_code == 429
            if reason == "cancel":
                active.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await active
            else:
                if reason == "disconnect":
                    messages.put_nowait({"type": "http.disconnect"})
                await asyncio.wait_for(active, 7)
                assert statuses == [499 if reason == "disconnect" else 504]
            assert pages[0].is_closed()
            assert not pages[0].context.browser.is_connected()
            assert (await api.post("/api/v1/crawl", json=other)).status_code == 403
    finally:
        if not active.done():
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)
