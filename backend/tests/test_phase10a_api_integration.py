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


def test_revoking_registration_cancels_an_in_flight_inspection(tmp_path, monkeypatch):
    import ipaddress

    from app import main
    from app.policy import Policy, Target

    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(tmp_path / "registry.db"))
    monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")

    async def run():
        started = asyncio.Event()
        finished = asyncio.Event()

        async def approve(self, url, **kwargs):
            return Target(url, ipaddress.IPv4Address("93.184.216.34"))

        async def inspect(target, **options):
            started.set()
            try:
                await asyncio.Future()
            finally:
                finished.set()

        monkeypatch.setattr(Policy, "approve_dynamic", approve)
        monkeypatch.setattr(main, "inspect_root", inspect)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1:8765"
        ) as client:
            registration = await client.post("/api/v1/registry/register", json={"url": "https://fixture.example/"})
            site = {"id": registration.json()["id"], "permission_confirmed": True}
            async with asyncio.timeout(3):
                running = asyncio.create_task(client.post("/api/v1/registry/inspect", json=site))
                await started.wait()
                revoked = await client.post("/api/v1/registry/revoke", json={"id": site["id"]})
                assert revoked.json()["verification_status"] == "revoked"
                refused = await running
                assert refused.status_code == 403
                assert finished.is_set()
                assert (await client.post("/api/v1/registry/inspect", json=site)).status_code == 403

    asyncio.run(run())


def test_expired_registration_cannot_start_a_passive_scan(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.dynamic_registry import DynamicRegistry

    path = tmp_path / "state.db"
    monkeypatch.setenv("MIRROR_DYNAMIC_STATE", str(path))
    monkeypatch.setenv("MIRROR_DYNAMIC_EGRESS", "1")
    registry = DynamicRegistry(path)
    start = datetime.now(timezone.utc) - timedelta(days=2)
    site = registry.register_website("https://example.com/", owner="owner", now=start)
    # Seed the verified state as a persisted expiry from a prior process.
    with registry._conn:
        registry._conn.execute(
            "UPDATE websites SET verification_status = 'verified', permitted_mode = 'verified_owner', "
            "verification_expires_at = ? WHERE id = ?",
            ((start + timedelta(days=1)).isoformat(), site.id),
        )
    registry.close()
    monkeypatch.setenv("MIRROR_OWNER", "owner")
    app = create_app()

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000",
        ) as client:
            expired = await client.post(
                "/api/v1/registry/inspect", json={"id": site.id, "permission_confirmed": True},
            )
            assert expired.status_code == 403
            assert "expired" in expired.json()["detail"]
            assert (await client.get("/api/v1/registry/history")).json() == []

    asyncio.run(check())
