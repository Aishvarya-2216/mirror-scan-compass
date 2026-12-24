"""Measure real concurrent Chromium scans against a local-only fixture."""

import argparse
import asyncio
import ipaddress
import json
from math import ceil
from pathlib import Path
from time import perf_counter

import httpx
from playwright.async_api import Error as BrowserError

from app.policy import Blocked, Target
from app.scanner import browser_pool_lifecycle, scan

MEMORY_FILE = Path("/sys/fs/cgroup/memory.current")
HTML = b"<!doctype html><title>MIRROR concurrency fixture</title><main>Ready</main>"


def memory_bytes() -> int | None:
    try:
        return int(MEMORY_FILE.read_text())
    except (OSError, ValueError):
        return None


async def sample_memory(samples: list[int]) -> None:
    while True:
        if (value := memory_bytes()) is not None:
            samples.append(value)
        await asyncio.sleep(0.1)


async def serve_fixture(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
            + f"Content-Length: {len(HTML)}\r\nConnection: close\r\n\r\n".encode()
            + HTML
        )
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def measure_scan(target: Target) -> dict[str, int | str | bool]:
    started = perf_counter()
    try:
        result = await scan(target)
        return {
            "success": result.status_code == 200,
            "duration_ms": round((perf_counter() - started) * 1000),
            "status_code": result.status_code,
        }
    except (Blocked, BrowserError, httpx.HTTPError, httpx.InvalidURL, OSError, TimeoutError) as exc:
        return {
            "success": False,
            "duration_ms": round((perf_counter() - started) * 1000),
            "error": type(exc).__name__,
        }


async def run(level: int, output: Path) -> int:
    server = await asyncio.start_server(serve_fixture, "127.0.0.1", 0)
    address = server.sockets[0].getsockname()
    target = Target(
        httpx.URL(f"http://127.0.0.1:{address[1]}/"),
        ipaddress.IPv4Address("127.0.0.1"),
    )
    samples: list[int] = []
    idle_memory = memory_bytes()
    sampler = asyncio.create_task(sample_memory(samples))
    try:
        async with browser_pool_lifecycle():
            attempts = await asyncio.gather(
                *(measure_scan(target) for _ in range(level))
            )
    finally:
        sampler.cancel()
        await asyncio.gather(sampler, return_exceptions=True)
        server.close()
        await server.wait_closed()

    latencies = sorted(int(attempt["duration_ms"]) for attempt in attempts)
    p95 = latencies[max(0, ceil(len(latencies) * 0.95) - 1)]
    result = {
        "concurrency": level,
        "attempts": attempts,
        "successful_scans": sum(attempt["success"] is True for attempt in attempts),
        "failed_scans": sum(attempt["success"] is not True for attempt in attempts),
        "p95_latency_ms": p95,
        "memory_idle_bytes": idle_memory,
        "memory_sampled_peak_bytes": max(samples, default=idle_memory),
        "memory_samples": len(samples),
        "memory_scope": "scanner process cgroup memory.current sampled every 100ms; includes page cache",
    }
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["failed_scans"] == 0 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--level", type=int, choices=(1, 5, 10, 20, 50), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.level, args.output)))
