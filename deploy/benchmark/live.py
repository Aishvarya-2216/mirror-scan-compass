"""Measure explicitly authorized public pages through the dynamic scanner API."""

import argparse
import asyncio
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx

from scan import image_ok, memory, sample_memory


def finding_evidence(finding):
    result = {key: finding[key] for key in ("url", "category", "title", "verification", "fingerprint")}
    result["document_status_finding"] = any(
        item.get("kind") == "network" and item.get("summary", "").startswith("Document response status ")
        for item in finding.get("evidence", [])
    )
    return result


def observe(report, evidence_directory=None):
    root = {"page": report["page"], "rendering": report.get("rendering"), "accessibility": report.get("accessibility")}
    pages = []
    for index, item in enumerate([root, *(report.get("routes") or [])]):
        page = item["page"]
        render = item.get("rendering") or {}
        audit = item.get("accessibility") or {}
        image = item.get("screenshot_jpeg") if index else report.get("screenshot_base64")
        jpeg = index > 0 or report.get("screenshot_media_type") == "image/jpeg"
        signature = b"\xff\xd8\xff" if jpeg else b"\x89PNG\r\n\x1a\n"
        screenshot = base64.b64decode(image) if image_ok(image, signature) else None
        filename = None
        if screenshot and evidence_directory:
            evidence_directory.mkdir(parents=True, exist_ok=True)
            filename = f"{index}.{'jpg' if jpeg else 'png'}"
            (evidence_directory / filename).write_bytes(screenshot)
        pages.append({"url": page["url"], "route_url": item.get("url", page["url"]),
                      "http_status": page["status_code"], "title": page["title"],
                      "rendering": render, "screenshot_captured": bool(screenshot),
                      "screenshot_file": f"{evidence_directory.name}/{filename}" if filename else None,
                      "screenshot_media_type": "image/jpeg" if jpeg else "image/png",
                      "screenshot_bytes": len(screenshot) if screenshot else 0,
                      "screenshot_sha256": sha256(screenshot).hexdigest() if screenshot else None,
                      "accessibility": audit.get("status"), "accessibility_reason": audit.get("reason"),
                      "failed_requests": page["failed_requests"], "javascript_error_count": len(page["javascript_errors"])})
    return {key: report.get(key) for key in (
        "coverage", "graph", "dependency_suggestions", "approved_dependency_origins", "blocked", "limitations",
        "failed_checks", "requests_used", "response_bytes", "timings",
        "request_limit", "response_byte_limit", "intercepted_requests", "asset_cache_hits", "asset_retries", "asset_recoveries",
        "document_retries", "document_recoveries",
    )} | {"pages": pages, "findings": [finding_evidence(finding) for finding in report.get("findings", [])]}


async def inspect(api, payload, evidence_directory):
    row = {}
    resume_token = None
    samples = []
    task = asyncio.create_task(sample_memory(samples))
    began = monotonic()
    try:
        result = await api.post("/api/v1/registry/inspect", json=payload)
        row["api_status"] = result.status_code
        report = result.json()
        row["observation"] = observe(report, evidence_directory) if result.is_success else report
        if result.is_success and "pages" in (report.get("coverage") or {}).get("limits", []):
            resume_token = report.get("resume_token")
    except (httpx.HTTPError, ValueError) as exc:
        row["error"] = type(exc).__name__
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    row["duration_ms"] = round((monotonic() - began) * 1000)
    row["scanner_peak_bytes"] = max(samples, default=memory())
    return row, resume_token


async def run(manifest, repetitions=1, screenshots=None, existing_only=False, continue_limited=False,
              continuation_pages=0, devices=("desktop",), shard=0, shards=1):
    token = os.environ["MIRROR_SERVICE_TOKEN"]
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8765", timeout=70, trust_env=False,
                                 headers={"Authorization": f"Bearer {token}"}) as api:
        existing = {}
        if existing_only:
            registry = await api.get("/api/v1/registry/websites")
            registry.raise_for_status()
            existing = {entry["canonical_url"]: entry["id"] for entry in registry.json()
                        if entry["verification_status"] not in {"revoked", "expired"}}
        output = []
        hosts = sorted({urlsplit(entry["url"]).hostname for entry in manifest})
        selected = set(hosts[shard::shards])
        targets = [(round_number, entry, device) for round_number in range(1, repetitions + 1)
                   for entry in manifest if urlsplit(entry["url"]).hostname in selected for device in devices]
        for index, (round_number, entry, device) in enumerate(targets):
            url = entry["url"]
            registration_status = None
            if existing_only:
                site_id = existing.get(url)
            else:
                registered = await api.post("/api/v1/registry/register", json={"url": url})
                registration_status = registered.status_code
                site_id = registered.json()["id"] if registered.is_success else None
            approved = entry.get("approved_dependencies", [])
            row = {
                "target": url, "repetition": round_number, "registration_status": registration_status,
                "approved_dependencies": approved, "device": device,
            }
            settings = {
                "device": device, "max_pages": entry.get("max_pages", 4),
                "max_depth": entry.get("max_depth", 1), "render_wait_ms": 12_000, "check_accessibility": True,
            }
            if entry.get("browser_mode"):
                settings["browser_mode"] = entry["browser_mode"]
            if entry.get("browser_session_confirmed"):
                settings["browser_session_confirmed"] = True
            if continuation_pages:
                settings["continuation_pages"] = continuation_pages
            row["scan_settings"] = settings
            prefix = f"s{shard}-" if shards > 1 else ""
            evidence_directory = screenshots / f"{prefix}scan-{index + 1:02d}" if screenshots else None
            if existing_only and site_id is None:
                row["error"] = "No active matching registration. The production registry was not modified."
            if site_id is not None:
                payload = settings | {
                    "id": site_id, "permission_confirmed": True, "generate_tests": False,
                    "dependency_origins": approved, "dependencies_confirmed": bool(approved),
                }
                result, resume_token = await inspect(api, payload, evidence_directory)
                row.update(result)
                if continue_limited and resume_token and round_number == repetitions:
                    # Retain the primary profile's metrics. A single optional
                    # continuation inspects its authorized frontier separately.
                    await asyncio.sleep(15)
                    continuation_dir = screenshots / f"{prefix}scan-{index + 1:02d}-continuation" if screenshots else None
                    continuation, _ = await inspect(api, payload | {"resume_token": resume_token}, continuation_dir)
                    row["continuation"] = continuation
            output.append(row)
            # A single request runs at a time. Space out site inspections and stay below the scanner quota.
            if index + 1 < len(targets):
                await asyncio.sleep(15)
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--owner-permission", action="store_true", required=True)
    parser.add_argument("--repetitions", type=int, choices=(1, 2), default=1)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--existing-only", action="store_true")
    parser.add_argument("--continue-limited", action="store_true", help="Resume page-limited scans once in the last round.")
    parser.add_argument("--continuation-pages", type=int, choices=range(5), default=0)
    parser.add_argument("--devices", nargs="+", choices=("desktop", "mobile"), default=["desktop"])
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--target", help="Run only an exact URL already in the authorized manifest.")
    arguments = parser.parse_args()
    if not 0 <= arguments.shard < arguments.shards or len(set(arguments.devices)) != len(arguments.devices):
        parser.error("Use a valid shard index and unique device profiles.")
    manifest = json.loads(arguments.manifest.read_text())
    if arguments.target:
        manifest = [entry for entry in manifest if entry["url"] == arguments.target]
        if len(manifest) != 1 or arguments.shards != 1:
            parser.error("The exact authorized target must occur once and use one shard.")
    if arguments.screenshots:
        arguments.screenshots.mkdir(parents=True, exist_ok=True)
    print(json.dumps(asyncio.run(run(
        manifest, arguments.repetitions, arguments.screenshots,
        arguments.existing_only, arguments.continue_limited, arguments.continuation_pages,
        arguments.devices, arguments.shard, arguments.shards,
    )), indent=2))
