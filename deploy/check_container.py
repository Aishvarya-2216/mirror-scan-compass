"""Run via docker compose exec -T scanner python - < deploy/check_container.py."""

import asyncio
import os
from pathlib import Path

import httpx

from app.demo.api import _approve
from app.demo.fixtures import site
from app.network import Budget
from app.scanner import browser_session, observe, open_page


async def check():
    assert os.getuid() == 10001 and os.environ["MIRROR_CLOUD"] == "1"
    cgroup = Path("/sys/fs/cgroup")
    assert (cgroup / "memory.max").read_text().strip() == str(1536 * 1024**2)
    assert (cgroup / "pids.max").read_text().strip() == "192"
    quota, period = map(int, (cgroup / "cpu.max").read_text().split())
    assert quota == period * 1.5
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765", trust_env=False
    ) as api:
        sites = "/api/v1/sites"
        assert (await api.get(sites)).status_code == 401
        api.headers["authorization"] = "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]
        assert (await api.post("/api/v1/scan", json={})).status_code == 403
        assert (
            await api.post(sites + "/inspect", json={"id": "1" * 32})
        ).status_code == 403
        assert (
            await api.post(sites + "/add", json={"origin": "https://169.254.169.254"})
        ).status_code == 422
    target = await _approve(site().origin, "/index.html")
    async with (
        browser_session(target) as browser,
        open_page(browser, target, Budget()) as (page, network),
    ):
        result = await observe(page, network)
        assert result.status_code == 200 and result.screenshot_base64.startswith(
            "iVBOR"
        )
        assert result.internal_links == [site().origin + "/missing.html"]
        count = rss = 0
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                args = path.read_bytes().split(b"\0")
                if (
                    b"headless_shell" not in args[0]
                    and b"chrome-headless-shell" not in args[0]
                ):
                    continue
                assert b"--no-sandbox" not in args
                rss += int((path.parent / "statm").read_text().split()[1]) * os.sysconf(
                    "SC_PAGE_SIZE"
                )
                count += 1
            except (ProcessLookupError, FileNotFoundError):
                continue
        assert count > 0
        print(
            f"Verified sandboxed Chromium {browser.version}, UID {os.getuid()}, HTTP 200 and PNG."
        )
        print(
            f"Chromium RSS sum at capture {rss / 2**20:.1f} MiB across {count} processes (includes shared pages)."
        )


asyncio.run(check())
