"""Drive the authenticated scanner endpoint inside its production container."""

import argparse
import asyncio
import base64
import binascii
import json
import os
import sys
from collections import deque
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx

from suite import AXE_LABELS, NATIVE_LABELS, SITES, expected_routes

MEMORY_FILE = Path("/sys/fs/cgroup/memory.current")
PROFILE = {
    "permission_confirmed": True, "device": "desktop", "render_wait_ms": 30_000,
    "check_accessibility": True, "max_pages": 3, "max_depth": 2,
    "generate_tests": False, "staging_confirmed": False,
}


def path_key(url):
    parsed = urlsplit(url)
    return parsed.path + ("?" + parsed.query if parsed.query else "")


def image_ok(value, signature):
    try:
        return bool(value and base64.b64decode(value, validate=True).startswith(signature))
    except (TypeError, ValueError, binascii.Error):
        return False


def memory():
    try:
        return int(MEMORY_FILE.read_text())
    except (OSError, ValueError):
        return None


async def sample_memory(samples):
    while True:
        value = memory()
        if value is not None:
            samples.append(value)
        await asyncio.sleep(0.2)


def evidence(report, host, expected):
    page = report["page"]
    routes = report.get("routes") or []
    rendered = [
        (page, report.get("rendering"), report.get("accessibility"),
         image_ok(report.get("screenshot_base64"), b"\xff\xd8\xff"
                  if report.get("screenshot_media_type") == "image/jpeg" else b"\x89PNG\r\n\x1a\n")),
        *[
            (route["page"], route.get("rendering"), route.get("accessibility"),
             image_ok(route.get("screenshot_jpeg"), b"\xff\xd8\xff"))
            for route in routes
        ],
    ]
    observations = {}
    axe_rules = set()
    for document, rendering, accessibility, has_image in rendered:
        route = path_key(document["url"])
        audit = accessibility or {}
        state = rendering or {}
        axe_rules.update(rule["rule"] for rule in audit.get("violations", []))
        observations[route] = {
            "http_status": document["status_code"],
            "title_matches": document["title"] == f"Ready {host} {route}",
            "render": state.get("status"),
            "timed_out": bool(state.get("timed_out")),
            "render_reasons": state.get("reasons") or [],
            "screenshot": has_image,
            "accessibility": audit.get("status"),
            "accessibility_reason": audit.get("reason"),
            "axe_rules": sorted(rule["rule"] for rule in audit.get("violations", [])),
        }
    nodes = report["graph"]["nodes"]
    graph = [{"route": path_key(node["url"]), "status": node["status_code"], "state": node["state"]}
             for node in nodes]
    coverage = report.get("coverage") or {}
    route_statuses = {node["route"]: node["status"] for node in graph if node["state"] == "scanned"}
    coverage_complete = (
        coverage.get("complete") is True
        and len(graph) == len(expected)
        and route_statuses == expected
    )

    def all_routes(predicate):
        return all(route in observations and predicate(observations[route]) for route in expected)

    render_complete = all_routes(lambda row: row["render"] == "settled" and row["title_matches"])
    screenshots_complete = all_routes(lambda row: row["screenshot"])
    accessibility_complete = all_routes(lambda row: row["accessibility"] == "complete")
    stages = [
        {key: item[key] for key in ("stage", "elapsed_ms", "remaining_ms", "outcome")}
        for item in report.get("timings", [])
    ]
    return {
        "target_http_status": page["status_code"],
        "coverage_complete": coverage_complete,
        "reported_coverage": coverage,
        "expected_routes": expected,
        "graph": graph,
        "pages": observations,
        "render_complete": render_complete,
        "screenshots_complete": screenshots_complete,
        "accessibility_complete": accessibility_complete,
        "successful_scan": coverage_complete and render_complete and screenshots_complete and accessibility_complete,
        "timed_out": any(item["outcome"] == "timeout" for item in stages)
        or any(row["timed_out"] for row in observations.values()),
        "timings": stages,
        "failed_checks": report.get("failed_checks") or [],
        "requests": report["requests_used"],
        "bytes": report["response_bytes"],
        "confirmed": sorted({
            finding["category"] for finding in report["findings"]
            if finding["verification"] == "confirmed"
        }),
        "suspected": sorted({
            finding["category"] for finding in report["findings"]
            if finding["verification"] == "suspected"
        }),
        "axe_findings": sorted(axe_rules),
    }


async def run(args):
    hosts = list(SITES)[args.shard::args.shards]
    starts = deque(maxlen=5)
    attempts = []
    headers = {"Authorization": "Bearer " + os.environ["MIRROR_SERVICE_TOKEN"]}
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765", headers=headers, timeout=70, trust_env=False,
    ) as api:
        status = await api.get("/api/v1/registry/status")
        status.raise_for_status()
        if status.json() != {"enabled": True, "ready": True}:
            raise RuntimeError("The authenticated dynamic scanner or its signed proxy is unavailable.")
        ids = {}
        for host in hosts:
            response = await api.post("/api/v1/registry/register", json={"url": f"https://{host}/"})
            response.raise_for_status()
            record = response.json()
            if record["verification_status"] != "unverified":
                raise RuntimeError("The benchmark must exercise passive authorization, without owner verification.")
            ids[host] = record["id"]

        for repetition in range(1, 4):
            for host in hosts:
                if len(starts) == starts.maxlen:
                    await asyncio.sleep(max(0.0, starts[0] + 60.25 - monotonic()))
                started = monotonic()
                starts.append(started)
                framework, profile = SITES[host]
                samples = []
                idle = memory()
                measure = asyncio.create_task(sample_memory(samples))
                row = {
                    "site": host, "framework": framework, "profile": profile, "repetition": repetition,
                    "native_labels": NATIVE_LABELS.get(profile, []),
                    "axe_labels": AXE_LABELS.get(profile, []),
                    "api_status": None, "api_report": False,
                    "successful_scan": False, "timed_out": False,
                }
                try:
                    response = await api.post("/api/v1/registry/inspect", json={**PROFILE, "id": ids[host]})
                    row["api_status"] = response.status_code
                    if response.is_success:
                        row.update(evidence(response.json(), host, expected_routes(profile)))
                        row["api_report"] = True
                    else:
                        row["failure"] = response.json().get("detail", "Scanner request refused.")
                        row["timed_out"] = response.status_code == 504
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    row["failure"] = type(exc).__name__
                    row["timed_out"] = isinstance(exc, httpx.TimeoutException)
                finally:
                    measure.cancel()
                    await asyncio.gather(measure, return_exceptions=True)
                row["duration_ms"] = round((monotonic() - started) * 1000)
                row["memory_idle_bytes"] = idle
                row["memory_sampled_peak_bytes"] = max(samples, default=idle)
                row["memory_samples"] = len(samples)
                attempts.append(row)
                print(f"{host} run {repetition} api={row['api_status']} complete={row['successful_scan']}",
                      file=sys.stderr, flush=True)
    return {"revision": args.revision, "shard": args.shard, "shards": args.shards, "configuration": PROFILE,
            "memory_scope": "scanner cgroup, sampled every 200ms while the request was active",
            "attempts": attempts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards <= len(SITES):
        parser.error("Shard must be in the range of configured shards.")
    print(json.dumps(asyncio.run(run(args)), indent=2))
