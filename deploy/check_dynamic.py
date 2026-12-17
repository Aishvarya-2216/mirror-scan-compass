"""Verify the private overlay. Pass an explicitly approved URL for a live smoke test."""

import asyncio
import os

import httpx

from app.url_safety import canonicalise_public_url


async def check() -> None:
    assert os.environ["MIRROR_DYNAMIC_EGRESS"] == "1"
    proxy_url = os.environ["MIRROR_EGRESS_PROXY_URL"]
    token = os.environ["MIRROR_SERVICE_TOKEN"]
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765", trust_env=False,
        headers={"authorization": f"Bearer {token}"}, timeout=20,
    ) as api:
        assert (await api.get("/api/v1/registry/status")).json() == {"enabled": True, "ready": True}
        bad = await api.post("/api/v1/registry/register", json={
            "url": "http://169.254.169.254/latest/meta-data/",
        })
        assert bad.status_code == 422

        # A request missing a signed grant is refused before DNS or any dialing.
        host = httpx.URL(proxy_url)
        reader, writer = await asyncio.open_connection(host.host, host.port)
        try:
            writer.write(b"CONNECT fixture.invalid:443 HTTP/1.1\r\nHost: fixture.invalid:443\r\n\r\n")
            await writer.drain()
            assert b"403 Forbidden" in await asyncio.wait_for(reader.readline(), 3)
        finally:
            writer.close()
            await writer.wait_closed()
        print("PASS authenticated API, metadata refusal, and proxy scope enforcement")

        target = os.getenv("CHECK_DYNAMIC_TARGET", "")
        if not target:
            return
        assert os.getenv("CHECK_DYNAMIC_PERMISSION") == "yes", "Confirm explicit owner permission."
        canonical = canonicalise_public_url(target)
        registered = await api.post("/api/v1/registry/register", json={"url": canonical.url})
        registered.raise_for_status()
        site_id = registered.json()["id"]
        try:
            report = await api.post("/api/v1/registry/inspect", json={
                "id": site_id, "permission_confirmed": True, "max_pages": 1, "max_depth": 0,
            })
            report.raise_for_status()
            evidence = report.json()
            status = evidence["page"]["status_code"]
            rendering = evidence.get("rendering") or {}
            print(f"Observed HTTP {status}, render {rendering.get('status', 'unavailable')}.")
            for stage in evidence.get("timings", []):
                print(f"{stage['stage']} {stage['elapsed_ms']} ms {stage['outcome']}")
            assert (
                200 <= status < 300 and rendering.get("status") == "settled"
                and evidence["screenshot_base64"] and evidence["requests_used"] >= 1
            ), "Live smoke requires a successful HTTP response, a settled render and a screenshot."
        finally:
            (await api.post("/api/v1/registry/revoke", json={"id": site_id})).raise_for_status()


asyncio.run(check())
