"""Summarize real public scan evidence without discarding failures or crawl limits."""

import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path

TARGET = 0.96


def percentile(values, fraction):
    ordered = sorted(value for value in values if value is not None)
    return ordered[ceil(len(ordered) * fraction) - 1] if ordered else None


def ratio(count, total):
    return {"count": count, "total": total, "rate": count / total if total else None}


def score(attempts):
    entries = []
    totals = Counter()
    status_counts = Counter()
    content_signals_present = False
    for attempt in attempts:
        report = attempt.get("observation") or {}
        pages = report.get("pages") or []
        graph = (report.get("graph") or {}).get("nodes", [])
        coverage = report.get("coverage") or {}
        for page in pages:
            rendering = page["rendering"]
            disposition = rendering.get("disposition")
            content_signals_present |= isinstance(rendering.get("content_visible"), bool)
            auth = disposition == "authentication_required" or page["http_status"] in (401, 407)
            if auth:
                totals["authentication_required_pages"] += 1
                continue
            totals["eligible_pages"] += 1
            if disposition == "policy_restricted" or page["http_status"] in (403, 429):
                totals["policy_restricted_pages"] += 1
            if rendering.get("status") == "settled" and 200 <= page["http_status"] < 300:
                totals["reported_settled_pages"] += 1
                if rendering.get("content_visible") is True:
                    totals["content_verified_pages"] += 1
            totals["screenshots"] += bool(page.get("screenshot_captured"))
            totals["accessibility"] += page.get("accessibility") == "complete"
            totals["page_timeouts"] += bool(rendering.get("timed_out"))
        # A failed/blocked/frontier route can be absent from the page evidence entirely.
        unobserved = max(0, len(graph) - len(pages))
        totals["eligible_pages"] += unobserved
        totals["unobserved_routes"] += unobserved

        entry = pages[0] if pages else {}
        rendering = entry.get("rendering") or {}
        if not pages or attempt.get("api_status") != 200:
            status = "failed"
        elif rendering.get("disposition") == "authentication_required" or entry["http_status"] in (401, 407):
            status = "authentication_required"
        elif any(
            page["rendering"].get("disposition") == "policy_restricted"
            or page["http_status"] in (403, 429)
            or any(request.get("policy_blocked") for request in page.get("failed_requests", []))
            for page in pages
        ):
            status = "policy_restricted"
        elif (
            coverage.get("complete")
            and all(200 <= page["http_status"] < 300 and page["rendering"].get("status") == "settled"
                    and page["rendering"].get("content_visible") is True
                    and page.get("screenshot_captured") and page.get("accessibility") == "complete" for page in pages)
        ):
            status = "complete"
        else:
            status = "incomplete"
        status_counts[status] += 1
        entries.append({"target": attempt["target"], "status": status, "api_status": attempt.get("api_status"),
                        "reported_coverage": coverage, "unobserved_routes": unobserved})
    eligible = len(attempts) - status_counts["authentication_required"]
    return {
        "attempt_statuses": dict(status_counts),
        "eligible_complete_scans": ratio(status_counts["complete"], eligible),
        "all_complete_scans": ratio(status_counts["complete"], len(attempts)),
        "eligible_content_verified_pages": (
            ratio(totals["content_verified_pages"], totals["eligible_pages"]) if content_signals_present else None
        ),
        "eligible_pages_reported_settled": ratio(totals["reported_settled_pages"], totals["eligible_pages"]),
        "eligible_page_screenshots": ratio(totals["screenshots"], totals["eligible_pages"]),
        "eligible_page_accessibility": ratio(totals["accessibility"], totals["eligible_pages"]),
        "authentication_required_pages": totals["authentication_required_pages"],
        "policy_restricted_pages": totals["policy_restricted_pages"],
        "unobserved_routes": totals["unobserved_routes"],
        "page_timeouts": totals["page_timeouts"],
        "api_timeouts": sum(attempt.get("api_status") == 504 or attempt.get("error") == "ReadTimeout" for attempt in attempts),
        "p95_duration_ms": percentile([attempt.get("duration_ms") for attempt in attempts], 0.95),
        "p95_scanner_peak_bytes": percentile([attempt.get("scanner_peak_bytes") for attempt in attempts], 0.95),
        "entries": entries,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    options = parser.parse_args()
    phases = {key: json.loads(getattr(options, key).read_text()) for key in ("baseline", "candidate")}
    for phase, rows in phases.items():
        if len(rows) < 4:
            parser.error(f"{phase} lacks the four required website attempts")
    print(json.dumps({"target": TARGET, "phases": {
        phase: {"metrics": score(rows), "raw": rows} for phase, rows in phases.items()
    }}, indent=2))
