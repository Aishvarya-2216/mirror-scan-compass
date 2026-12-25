"""Measure real concurrent Chromium scans against a local-only fixture.

Memory telemetry reads cgroup v2 (``/sys/fs/cgroup/memory.current``) and
cgroup v1 (``/sys/fs/cgroup/memory/memory.usage_in_bytes``), with Docker
container detection and per-process tree accounting for Chromium descendants.
Missing telemetry is reported as null rather than silently treated as zero.
"""

import argparse
import asyncio
import ipaddress
import json
import os
import re
from math import ceil
from pathlib import Path
from time import perf_counter

import httpx
from playwright.async_api import Error as BrowserError

from app.policy import Blocked, Target
from app.scanner import browser_pool_lifecycle, scan

CGROUP_V2_MEMORY = Path("/sys/fs/cgroup/memory.current")
CGROUP_V1_MEMORY = Path("/sys/fs/cgroup/memory/memory.usage_in_bytes")
PROC_CGROUP = Path("/proc/1/cgroup")
DOCKER_MARKER = Path("/.dockerenv")
MEMORY_BYTES_LABELS = ("idle", "peak", "p50", "p95", "per_scan")

HTML = (
    b"<!doctype html><html lang=en><meta charset=utf-8>"
    b"<meta name=viewport content='width=device-width, initial-scale=1'>"
    b"<title>MIRROR concurrency fixture</title>"
    b"<main>Ready</main>"
)


def _read_cgroup_value(path: Path) -> int | None:
    try:
        return int(path.read_text().strip().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _in_docker() -> bool:
    if DOCKER_MARKER.exists():
        return True
    try:
        text = PROC_CGROUP.read_text(errors="replace")
    except OSError:
        return False
    return "docker" in text or "/kubepods" in text or "containerd" in text


def memory_bytes() -> int | None:
    """Read scanner-container memory from cgroup v2, then cgroup v1.

    Returns null when neither cgroup controller is readable (e.g. Windows
    dev machines without WSL2/Linux containers). Callers must treat null as
    "unavailable", never as zero.
    """
    value = _read_cgroup_value(CGROUP_V2_MEMORY)
    if value is not None:
        return value
    return _read_cgroup_value(CGROUP_V1_MEMORY)


def process_tree_memory() -> int | None:
    """Best-effort RSS sum for the current process and Chromium descendants.

    Falls back to cgroup memory when /proc is unavailable. Returns null when
    no memory source is readable.
    """
    cgroup = memory_bytes()
    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError:
        return cgroup
    try:
        current = psutil.Process()
        total = current.memory_info().rss
        for child in current.children(recursive=True):
            try:
                total += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return total
    except (psutil.Error, OSError):
        return cgroup


def percentile(samples: list[int], fraction: float) -> int | None:
    if not samples:
        return None
    ordered = sorted(samples)
    index = max(0, ceil(len(ordered) * fraction) - 1)
    return ordered[index]


async def sample_memory(samples: list[int]) -> None:
    while True:
        value = process_tree_memory()
        if value is not None:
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


async def measure_scan(target: Target) -> dict:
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
    idle_memory = process_tree_memory()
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
    p95 = latencies[max(0, ceil(len(latencies) * 0.95) - 1)] if latencies else None
    p50 = percentile(latencies, 0.5)
    peak = max(samples, default=idle_memory)
    p95_mem = percentile(samples, 0.95)
    p50_mem = percentile(samples, 0.5)
    per_scan = (peak - (idle_memory or 0)) if (peak is not None and idle_memory is not None) else None
    result = {
        "concurrency": level,
        "attempts": attempts,
        "successful_scans": sum(attempt["success"] is True for attempt in attempts),
        "failed_scans": sum(attempt["success"] is not True for attempt in attempts),
        "p95_latency_ms": p95,
        "p50_latency_ms": p50,
        "memory_idle_bytes": idle_memory,
        "memory_sampled_peak_bytes": peak,
        "memory_p50_bytes": p50_mem,
        "memory_p95_bytes": p95_mem,
        "memory_per_scan_bytes": per_scan,
        "memory_samples": len(samples),
        "memory_sampling_interval_ms": 100,
        "memory_scope": "scanner process tree RSS including Chromium descendants; "
        "falls back to cgroup memory.current/memory.usage_in_bytes; null when unreadable",
        "in_docker": _in_docker(),
        "cgroup_source": (
            "v2" if CGROUP_V2_MEMORY.exists() else ("v1" if CGROUP_V1_MEMORY.exists() else "none")
        ),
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
