"""Small production-Compose diagnostic against the internal HTTPS test application."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

import httpx

SITE = "https://catalog.mirror-test.example"


async def check():
    headers = {"Authorization": "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]}
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8765", headers=headers, timeout=40, trust_env=False) as api:
        async def post(path, body):
            return await api.post("/api/v1/registry/" + path, json=body)

        async def register(path):
            result = await post("register", {"url": SITE + path})
            result.raise_for_status()
            return result.json()["id"]

        async def inspect(site_id, **options):
            result = await post("inspect", {
                "id": site_id, "permission_confirmed": True, "max_pages": 1, "max_depth": 1,
                "check_accessibility": True, **options,
            })
            result.raise_for_status()
            report = result.json()
            assert report["screenshot_base64"] and report["accessibility"]["status"] == "complete"
            assert any(item["stage"] == "browser_close" and item["outcome"] == "ok" for item in report["timings"])
            return report

        ready = await register("/session")
        passive = await inspect(ready)
        assert passive["browser_mode"] == "passive" and passive["rendering"]["status"] != "settled"
        anonymous = await inspect(ready, browser_mode="real_browser", browser_session_confirmed=True)
        assert anonymous["browser_mode"] == "real_browser"
        assert anonymous["page"]["title"] == "Anonymous session ready"
        # Full scan: the session page and its linked route are inspected in one pass.
        assert anonymous["coverage"]["complete"] and anonymous["coverage"]["visited_pages"] == 2
        assert anonymous["routes"][0]["page"]["status_code"] == 200
        assert anonymous["routes"][0]["accessibility"]["status"] == "complete"

        blocked = await inspect(await register("/session/blocked"), browser_mode="real_browser",
                                browser_session_confirmed=True)
        assert blocked["page"]["title"] == "Bootstrap requests: 0"
        assert any(item["kind"] == "non_passive_method" and item["method"] == "POST"
                   for item in blocked["rendering"]["resource_evidence"])

        private = await register("/session/private")
        authorization = {"id": private, "permission_confirmed": True, "browser_mode": "authenticated",
                         "browser_session_confirmed": True}
        assert (await post("inspect", authorization)).status_code == 403
        challenge = await post("verify/start", {"id": private, "method": "well_known"})
        challenge.raise_for_status()
        Path("/fixture-verification.txt").write_text(challenge.json()["expected_record"])
        verified = await post("verify/complete", {"id": private})
        verified.raise_for_status()
        assert verified.json()["verified"], verified.json()["message"]

        session_dir = Path(os.environ["MIRROR_TEST_SESSION_DIR"])
        session_dir.mkdir(mode=0o700, exist_ok=True)
        session_file = session_dir / f"{private}.json"
        session_file.touch(mode=0o600, exist_ok=False)
        try:
            session_file.write_text(json.dumps({
                "origin": SITE, "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
                "reviewed_requests": ["/session/private"],
                "cookies": [{"name": "fixture_account", "value": "disposable"}],
            }))
            signed_in = await inspect(private, browser_mode="authenticated", browser_session_confirmed=True)
            assert signed_in["browser_mode"] == "authenticated" and signed_in["page"]["title"] == "Disposable account"
            assert signed_in["coverage"]["complete"]
            assert "fixture_account" not in json.dumps(signed_in)
        finally:
            session_file.unlink()
            Path("/fixture-verification.txt").write_text("")
        print("PASS passive isolation, real first-party hydration, full-scan linked coverage, POST refusal and verified test session")


asyncio.run(check())
