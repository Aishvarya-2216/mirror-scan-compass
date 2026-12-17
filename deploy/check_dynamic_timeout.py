"""Exercise the real sandboxed scanner and signed egress proxy in Compose."""

import asyncio
import os

import httpx

from app.verification import fetch_well_known, resolve_dns_txt

SITE = "https://catalog.mirror-test.example"


async def check():
    headers = {"Authorization": "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]}
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765", headers=headers, timeout=46, trust_env=False,
    ) as api:
        async def register(path):
            response = await api.post("/api/v1/registry/register", json={"url": SITE + path})
            response.raise_for_status()
            result = response.json()
            assert result["verification_status"] == "unverified"
            return result["id"]

        async def scan(site_id, **options):
            response = await api.post("/api/v1/registry/inspect", json={
                "id": site_id, "permission_confirmed": True, **options,
            })
            response.raise_for_status()
            report = response.json()
            stages = {entry["stage"]: entry["outcome"] for entry in report["timings"]}
            assert stages["target_dns"] == stages["document_fetch"] == stages["browser_close"] == "ok", stages
            return report

        stalled = await scan(await register("/stalled"), max_pages=1, max_depth=0)
        assert stalled["page"]["status_code"] == 200 and not stalled["coverage"]["complete"]
        assert any(
            item["stage"] == "page_metadata" and item["outcome"] == "timeout"
            for item in stalled["timings"]
        )
        print("PASS renderer stall returned partial evidence and closed Chromium")

        site = await register("/")
        one = await scan(site, max_pages=1, max_depth=0)
        assert one["page"]["title"] == "Catalog hydrated" and one["screenshot_base64"]
        assert one["coverage"]["visited_pages"] == 1 and one["resume_token"]

        two = await scan(site, resume_token=one["resume_token"], max_pages=1, max_depth=1)
        assert two["coverage"]["visited_pages"] == 2 and two["resume_token"]
        final = await scan(site, resume_token=two["resume_token"], max_pages=1, max_depth=1)
        assert final["coverage"]["visited_pages"] == 3 and final["coverage"]["complete"]
        assert all(route["screenshot_jpeg"] for route in final["routes"])
        print("PASS live transport, SPA hydration, coverage and continuation")

        slow = await scan(await register("/slow"), max_pages=1, max_depth=0, render_wait_ms=30_000)
        assert slow["page"]["status_code"] == 200
        assert slow["page"]["title"] == "Late asset loaded"
        assert slow["rendering"]["status"] in {"partial", "incomplete"}
        assert not slow["coverage"]["complete"]
        print("PASS late asset loaded through renewed grant and slow resource returned partial evidence")

        txt = await asyncio.to_thread(resolve_dns_txt, "_mirror-verification.catalog.mirror-test.example")
        assert '"mirror-verify=controlled-fixture"' in txt
        body = await asyncio.to_thread(fetch_well_known, SITE + "/.well-known/mirror-verification.txt")
        assert body and body.strip() == "mirror-verify=controlled-fixture"
        print("PASS DNS TXT and pinned HTTPS verification transports")


asyncio.run(check())
