"""Measure explicitly authorized public pages through the dynamic scanner API."""

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
from time import monotonic

import httpx

from scan import image_ok, memory, sample_memory


def observe(report):
    root = {"page": report["page"], "rendering": report.get("rendering"), "accessibility": report.get("accessibility")}
    pages = []
    for index, item in enumerate([root, *(report.get("routes") or [])]):
        page = item["page"]
        render = item.get("rendering") or {}
        audit = item.get("accessibility") or {}
        image = item.get("screenshot_jpeg") if index else report.get("screenshot_base64")
        signature = b"\xff\xd8\xff" if index else b"\x89PNG\r\n\x1a\n"
        # Keep the live artifacts evidence-focused. Screenshots stay in the private API report.
        pages.append({"url": page["url"], "http_status": page["status_code"], "title": page["title"],
                      "rendering": render, "screenshot_captured": image_ok(image, signature),
                      "screenshot_bytes": len(base64.b64decode(image)) if image_ok(image, signature) else 0,
                      "accessibility": audit.get("status"), "accessibility_reason": audit.get("reason"),
                      "failed_requests": page["failed_requests"], "javascript_error_count": len(page["javascript_errors"])})
    return {key: report.get(key) for key in (
        "coverage", "graph", "dependency_suggestions", "approved_dependency_origins", "blocked", "limitations",
        "failed_checks", "requests_used", "response_bytes", "timings",
    )} | {"pages": pages}


async def run(manifest):
    token = os.environ["MIRROR_SERVICE_TOKEN"]
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8765", timeout=70, trust_env=False,
                                 headers={"Authorization": f"Bearer {token}"}) as api:
        output = []
        for entry in manifest:
            url = entry["url"]
            registered = await api.post("/api/v1/registry/register", json={"url": url})
            approved = entry.get("approved_dependencies", [])
            row = {"target": url, "registration_status": registered.status_code, "approved_dependencies": approved}
            if registered.is_success:
                payload = {"id": registered.json()["id"], "permission_confirmed": True, "device": "desktop",
                           "max_pages": 4, "max_depth": 1, "render_wait_ms": 12_000, "check_accessibility": True,
                           "generate_tests": False, "dependency_origins": approved, "dependencies_confirmed": bool(approved)}
                row["scan_settings"] = {key: payload[key] for key in ("max_pages", "max_depth", "render_wait_ms", "device", "check_accessibility")}
                samples = []
                task = asyncio.create_task(sample_memory(samples))
                began = monotonic()
                try:
                    result = await api.post("/api/v1/registry/inspect", json=payload)
                    row["api_status"] = result.status_code
                    row["observation"] = observe(result.json()) if result.is_success else result.json()
                except httpx.HTTPError as exc:
                    row["error"] = type(exc).__name__
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                row["duration_ms"] = round((monotonic() - began) * 1000)
                row["scanner_peak_bytes"] = max(samples, default=memory())
            output.append(row)
            # A single request runs at a time. Space out site inspections and stay below the scanner quota.
            await asyncio.sleep(15)
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--owner-permission", action="store_true", required=True)
    arguments = parser.parse_args()
    print(json.dumps(asyncio.run(run(json.loads(arguments.manifest.read_text()))), indent=2))
