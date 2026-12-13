"""Run via docker compose exec -T scanner python - < deploy/check_container.py."""

import asyncio
import base64
import time
import os
from pathlib import Path

import httpx

from app.demo.api import _approve
from app.demo.fixtures import site
from app.network import Budget
from app.scanner import browser_session, observe, open_page


async def sample_cpu(samples, cgroup):
    def usage():
        values = dict(
            line.split() for line in (cgroup / "cpu.stat").read_text().splitlines()
        )
        return int(values["usage_usec"])

    before, cpu = time.monotonic(), usage()
    while True:
        await asyncio.sleep(0.1)
        after, new_cpu = time.monotonic(), usage()
        samples.append((new_cpu - cpu) / 10000 / (after - before))
        before, cpu = after, new_cpu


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
    samples = []
    monitor = asyncio.create_task(sample_cpu(samples, cgroup))
    start = time.monotonic()
    target = await _approve(site().origin, "/index.html")
    async with browser_session(target) as browser:
        print(f"Browser bootstrap ms {1000 * (time.monotonic() - start):.1f}")
        async with open_page(browser, target, Budget()) as (page, network):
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

    assert not browser.is_connected()
    print(f"Browser through cleanup ms {1000 * (time.monotonic() - start):.1f}")
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765",
        trust_env=False,
        headers={"authorization": "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]},
        timeout=60,
    ) as api:
        # Controlled fixture only. One concurrent request must be rejected.
        async def scan():
            return await api.post(
                "/api/v1/demo/scan",
                json={
                    "path": "/index.html",
                    "include_screenshot": True,
                    "include_regression": True,
                },
            )

        pair = await asyncio.gather(scan(), scan())
        assert sorted(r.status_code for r in pair) == [200, 429]
        for response in [next(r for r in pair if r.status_code == 200), await scan()]:
            response.raise_for_status()
            data = response.json()
            png = base64.b64decode(data["screenshot_base64"], validate=True)
            assert png.startswith(b"\x89PNG") and data["suite"]["generated"] > 0
            assert any(b["category"] == "broken_link" for b in data["crawl"]["bugs"])
            print(
                f"Demo API ms {response.elapsed.total_seconds() * 1000:.1f}, JSON bytes {len(response.content)}, PNG bytes {len(png)}"
            )
    monitor.cancel()
    await asyncio.gather(monitor, return_exceptions=True)
    print(
        f"Scanner sampled peak CPU {max(samples):.1f}% of one core at ~100 ms, including probe"
    )
    print(
        "Verified cleanup, overlap denial (429), next scan and generated fixture tests."
    )


asyncio.run(check())
