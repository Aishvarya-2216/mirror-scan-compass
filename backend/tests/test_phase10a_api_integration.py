"""End-to-end FastAPI integration tests for DynamicRegistry API routes."""

import asyncio
from pathlib import Path

import httpx

from app.main import create_app


def test_dynamic_registry_api_lifecycle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))
    monkeypatch.setenv("MIRROR_OWNER", "owner")
    app = create_app()

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            headers = {"host": "127.0.0.1:8000"}

            # Rejects unsafe private/metadata URL
            bad = await client.post(
                "/api/v1/registry/register",
                json={"url": "http://169.254.169.254/latest/meta-data/", "requested_mode": "public_passive"},
                headers=headers,
            )
            assert bad.status_code == 422

            # Registers valid public URL
            reg = await client.post(
                "/api/v1/registry/register",
                json={"url": "https://example.com/docs", "requested_mode": "public_passive"},
                headers=headers,
            )
            assert reg.status_code == 200
            site = reg.json()
            assert site["permitted_mode"] == "public_passive"
            assert site["verification_status"] == "unverified"

            # Lists registered site
            listed = await client.get("/api/v1/registry/websites", headers=headers)
            assert listed.status_code == 200
            assert any(item["id"] == site["id"] for item in listed.json())

            # Starts DNS challenge
            challenge = await client.post(
                "/api/v1/registry/verify/start",
                json={"id": site["id"], "method": "dns_txt"},
                headers=headers,
            )
            assert challenge.status_code == 200
            assert challenge.json()["expected_record"].startswith("mirror-verify=")

            # Revokes site and ensures inspection is blocked
            revoked = await client.post(
                "/api/v1/registry/revoke",
                json={"id": site["id"]},
                headers=headers,
            )
            assert revoked.status_code == 200
            assert revoked.json()["verification_status"] == "revoked"

            inspected = await client.post(
                "/api/v1/registry/inspect",
                json={"id": site["id"], "mobile": False, "generate_tests": False},
                headers=headers,
            )
            assert inspected.status_code == 403

            # Revoked site cannot start or complete a new verification challenge
            re_start = await client.post(
                "/api/v1/registry/verify/start",
                json={"id": site["id"], "method": "dns_txt"},
                headers=headers,
            )
            assert re_start.status_code == 404

            re_complete = await client.post(
                "/api/v1/registry/verify/complete",
                json={"id": site["id"]},
                headers=headers,
            )
            assert re_complete.status_code == 404

    asyncio.run(_run())
