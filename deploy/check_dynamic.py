"""End-to-end Phase 10B check inside the scanner container.

Run via:
  docker compose -f compose.yaml -f deploy/egress-proxy.yaml \
      exec -T scanner python - < deploy/check_dynamic.py

Prerequisites: the egress overlay is up (`MIRROR_DYNAMIC_EGRESS=1` and
`MIRROR_EGRESS_PROXY_URL` set on the scanner, egress-proxy healthy), so the
scanner can reach a public host only through the policy-enforcing proxy.

Exercises, against the real API and a real Chromium:
  1. cloud-metadata registration is refused (422);
  2. a public URL registers as `public_passive`;
  3. a DNS-TXT challenge is issued, and completing it without the record
     published fails with accurate guidance (never "resolver unavailable"
     unless DNS genuinely cannot be reached);
  4. inspecting the public target succeeds through the egress proxy with a
     screenshot (scan-specific authorisation — the static allowlist is empty
     in this deployment);
  5. after revocation, inspection is refused (403).

Target defaults to https://example.com/ (override with CHECK_DYNAMIC_TARGET).
"""

import asyncio
import base64
import os
import time

import httpx

BASE_URL = os.getenv("CHECK_DYNAMIC_BASE_URL", "http://127.0.0.1:8765")
TARGET = os.getenv("CHECK_DYNAMIC_TARGET", "https://example.com/")


async def check() -> None:
    started = time.monotonic()
    assert os.getenv("MIRROR_DYNAMIC_EGRESS") == "1", (
        "MIRROR_DYNAMIC_EGRESS must be 1 (run with -f deploy/egress-proxy.yaml)"
    )
    proxy = os.getenv("MIRROR_EGRESS_PROXY_URL", "").strip()
    assert proxy, "MIRROR_EGRESS_PROXY_URL must be set by the egress overlay"
    print(f"Dynamic egress enabled via proxy {proxy}")

    headers = {"authorization": "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]} if (
        os.getenv("MIRROR_SERVICE_TOKEN")
    ) else {}
    async with httpx.AsyncClient(
        base_url=BASE_URL, trust_env=False, headers=headers, timeout=120
    ) as api:
        # 1) SSRF/metadata registrations never enter the registry.
        bad = await api.post(
            "/api/v1/registry/register",
            json={
                "url": "http://169.254.169.254/latest/meta-data/",
                "requested_mode": "public_passive",
            },
        )
        assert bad.status_code == 422, f"metadata registration: {bad.status_code} {bad.text}"
        print("PASS metadata URL registration refused (422)")

        # 2) Public registration.
        reg = await api.post(
            "/api/v1/registry/register",
            json={"url": TARGET, "requested_mode": "public_passive"},
        )
        assert reg.status_code == 200, f"register: {reg.status_code} {reg.text}"
        site = reg.json()
        assert site["permitted_mode"] == "public_passive"
        print(f"PASS registered {site['canonical_url']} as public_passive")

        # 3) DNS-TXT challenge lifecycle with accurate failure messaging.
        challenge = await api.post(
            "/api/v1/registry/verify/start",
            json={"id": site["id"], "method": "dns_txt"},
        )
        assert challenge.status_code == 200, f"verify/start: {challenge.status_code} {challenge.text}"
        assert challenge.json()["expected_record"].startswith("mirror-verify=")
        completed = await api.post(
            "/api/v1/registry/verify/complete", json={"id": site["id"]}
        )
        assert completed.status_code == 200, f"verify/complete: {completed.status_code} {completed.text}"
        body = completed.json()
        assert body["verified"] is False  # example.com does not publish our token
        message = body["message"]
        assert "unavailable" not in message, f"resolver should have answered, got: {message}"
        print(f"PASS DNS TXT verification attempted via real resolver: {message}")

        # 4) Scan-specific authorisation + pinned/proxied fetch + Chromium.
        inspected = await api.post(
            "/api/v1/registry/inspect",
            json={"id": site["id"], "mobile": False, "generate_tests": False},
        )
        assert inspected.status_code == 200, f"inspect: {inspected.status_code} {inspected.text[:400]}"
        report = inspected.json()
        assert report["page"]["url"].startswith(TARGET.rstrip("/")), report["page"]["url"]
        assert report["page"]["status_code"] == 200, report["page"]["status_code"]
        png = base64.b64decode(report["screenshot_base64"], validate=True)
        assert png.startswith(b"\x89PNG")
        assert report["requests_used"] >= 1
        print(
            f"PASS dynamic inspect via egress proxy: {report['page']['title']!r} "
            f"HTTP {report['page']['status_code']}, {report['requests_used']} requests, "
            f"{len(png)}-byte PNG screenshot, {len(report['blocked'])} blocked requests logged"
        )

        # 5) Revocation closes the authorisation immediately.
        revoked = await api.post("/api/v1/registry/revoke", json={"id": site["id"]})
        assert revoked.status_code == 200 and revoked.json()["verification_status"] == "revoked"
        again = await api.post(
            "/api/v1/registry/inspect",
            json={"id": site["id"], "mobile": False, "generate_tests": False},
        )
        assert again.status_code == 403, f"revoked inspect: {again.status_code} {again.text}"
        print("PASS revoked registration refused inspection (403)")

    print(f"Phase 10B dynamic check passed in {time.monotonic() - started:.1f}s")


asyncio.run(check())
