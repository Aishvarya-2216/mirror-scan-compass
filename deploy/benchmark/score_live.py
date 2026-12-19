"""Summarize real public scan evidence without discarding failures or crawl limits."""

import argparse
import json
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from urllib.parse import urlsplit

TARGET = 0.96
EVIDENCE_TARGET = 0.99
P95_TARGET_MS = 20_000


def http_origin(address):
    url = urlsplit(address)
    return url.scheme, url.netloc


def percentile(values, fraction):
    ordered = sorted(value for value in values if value is not None)
    return ordered[ceil(len(ordered) * fraction) - 1] if ordered else None


def ratio(count, total):
    return {"count": count, "total": total, "rate": count / total if total else None}


def policy_restricted(page):
    render = page["rendering"]
    if render.get("disposition") == "policy_restricted" or page["http_status"] in (403, 407, 429):
        return True
    typed = render.get("resource_evidence")
    if typed:
        return any(issue["kind"] in {
            "approval_required", "policy_restricted", "scanner_limit", "non_passive_method",
        } for issue in typed)
    return any(request.get("policy_blocked") for request in page.get("failed_requests", []))


def score(attempts):
    entries = []
    totals = Counter()
    status_counts = Counter()
    website_health_counts = Counter()
    resource_causes = Counter()
    execution_complete_scans = 0
    content_signals_present = False
    for attempt in attempts:
        report = attempt.get("observation") or {}
        pages = report.get("pages") or []
        graph = (report.get("graph") or {}).get("nodes", [])
        coverage = report.get("coverage") or {}
        target_defects = []
        for page in pages:
            rendering = page["rendering"]
            disposition = rendering.get("disposition")
            content_signals_present |= isinstance(rendering.get("content_visible"), bool)
            auth = disposition == "authentication_required" or page["http_status"] == 401
            if auth:
                totals["authentication_required_pages"] += 1
                continue
            totals["eligible_pages"] += 1
            if policy_restricted(page):
                totals["policy_restricted_pages"] += 1
            if page["http_status"] >= 400 and page["http_status"] not in (403, 407, 429):
                target_defects.append({"kind": "document_status", "url": page["url"], "status": page["http_status"]})
            for issue in rendering.get("resource_evidence", []):
                resource_causes[issue["kind"]] += issue["count"]
                if issue["kind"] == "target_defect":
                    target_defects.append(issue)
            if rendering.get("status") == "settled" and 200 <= page["http_status"] < 300:
                totals["reported_settled_pages"] += 1
                if rendering.get("content_visible") is True:
                    totals["content_verified_pages"] += 1
            totals["screenshots"] += bool(page.get("screenshot_captured"))
            totals["accessibility"] += page.get("accessibility") == "complete"
            totals["page_timeouts"] += bool(rendering.get("timed_out"))
        # A failed/blocked/frontier route can be absent from the page evidence entirely.
        if pages and all("route_url" in page for page in pages):
            observed = {page["route_url"] for page in pages}
            unobserved = sum(node["url"] not in observed for node in graph)
        else:
            unobserved = max(0, len(graph) - len(pages))
        if not pages and not graph:
            # The requested entry itself is known even if registration,
            # navigation or the API failed before producing discovery evidence.
            unobserved = 1
        totals["eligible_pages"] += unobserved
        totals["unobserved_routes"] += unobserved

        timings = report.get("timings") or []
        totals["operation_timeouts"] += sum(stage["outcome"] == "timeout" for stage in timings)
        cleanup_verified = any(stage["stage"] == "browser_close" and stage["outcome"] == "ok" for stage in timings)
        evidence_stage_failed = any(
            stage["outcome"] in {"error", "timeout", "cancelled"} and stage["stage"] != "render_readiness"
            for stage in timings
        )
        execution_complete = (
            attempt.get("api_status") == 200 and bool(pages) and not unobserved and cleanup_verified
            and not evidence_stage_failed and not report.get("failed_checks")
            and all(page.get("screenshot_captured") and page.get("accessibility") == "complete" for page in pages)
        )
        execution_complete_scans += execution_complete
        totals["target_defect_observations"] += len(target_defects)
        entry = pages[0] if pages else {}
        rendering = entry.get("rendering") or {}
        if not pages or attempt.get("api_status") != 200:
            status = "failed"
        elif rendering.get("disposition") == "authentication_required" or entry["http_status"] == 401:
            status = "authentication_required"
        elif any(policy_restricted(page) for page in pages):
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
        health = (
            "defects_observed" if target_defects else "authentication_required" if status == "authentication_required"
            else "healthy_within_scope" if status == "complete" else "unverified"
        )
        website_health_counts[health] += 1
        entries.append({"target": attempt["target"], "repetition": attempt.get("repetition", 1),
                        "device": attempt.get("device", "desktop"),
                        "status": status, "api_status": attempt.get("api_status"),
                        "scanner_execution_complete": execution_complete, "website_health": health,
                        "target_defects": target_defects, "reported_coverage": coverage, "unobserved_routes": unobserved})
    eligible = len(attempts) - status_counts["authentication_required"]
    return {
        "attempt_statuses": dict(status_counts),
        "scanner_execution_complete": ratio(execution_complete_scans, len(attempts)),
        "website_health": dict(website_health_counts),
        "resource_cause_observations": dict(resource_causes),
        "target_defect_observations": totals["target_defect_observations"],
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
        "operation_timeouts": totals["operation_timeouts"],
        "api_timeouts": sum(attempt.get("api_status") == 504 or attempt.get("error") == "ReadTimeout" for attempt in attempts),
        "p95_duration_ms": percentile([attempt.get("duration_ms") for attempt in attempts], 0.95),
        "p95_scanner_peak_bytes": percentile([attempt.get("scanner_peak_bytes") for attempt in attempts], 0.95),
        "entries": entries,
    }


def audit_labelled_urls(attempts, labels):
    """Score only the independently checked document and resource URLs."""
    if not any("findings" in (row.get("observation") or {}) for row in attempts):
        return None
    decisions = []
    for row in attempts:
        report = row.get("observation") or {}
        pages = report.get("pages") or []
        for label in labels:
            if row["target"] != label["target"]:
                continue
            url = label["url"]
            if label["kind"] == "document_status":
                observed = any(page["url"] == url for page in pages)
                predicted = any(
                    finding["url"] == url and finding["verification"] == "confirmed"
                    and finding["category"] in {"broken_link", "http_error"}
                    and finding.get("document_status_finding", finding["title"].startswith(
                        ("Page responds with HTTP ", "Broken internal link returns HTTP ")
                    ))
                    for finding in report.get("findings", [])
                )
            else:
                predicted = any(
                    issue["url"] == url and issue["kind"] == "target_defect"
                    for page in pages for issue in page["rendering"].get("resource_evidence", [])
                ) or f"The requested media source did not return audio or video. · {url}" in (report.get("blocked") or [])
                observed = any(page["url"] == label["target"] for page in pages)
            positive = label["independent_defect"]
            if positive:
                result = "tp" if predicted else "fn"
            elif predicted:
                result = "fp"
            else:
                result = "tn" if observed else "unobserved_negative"
            decisions.append({"target": row["target"], "url": url, "repetition": row.get("repetition", 1),
                              "device": row.get("device", "desktop"), "result": result})
    totals = Counter(decision["result"] for decision in decisions)
    tp, fp, fn = (totals[key] for key in ("tp", "fp", "fn"))
    return {"tp": tp, "fp": fp, "fn": fn, "tn": totals["tn"], "unobserved_negatives": totals["unobserved_negative"],
            "precision": ratio(tp, tp + fp)["rate"], "recall": ratio(tp, tp + fn)["rate"],
            "f1": ratio(2 * tp, 2 * tp + fp + fn)["rate"], "decisions": decisions}


def release_gates(candidate):
    required_rates = {
        "eligible_complete_scans": TARGET, "eligible_content_verified_pages": TARGET,
        "eligible_page_screenshots": EVIDENCE_TARGET, "eligible_page_accessibility": EVIDENCE_TARGET,
    }
    gates = {
        key: bool(candidate[key] and candidate[key]["rate"] is not None and candidate[key]["rate"] >= threshold)
        for key, threshold in required_rates.items()
    }
    gates["p95_under_20_seconds"] = (
        candidate["p95_duration_ms"] is not None and candidate["p95_duration_ms"] < P95_TARGET_MS
    )
    gates["zero_timeouts"] = candidate["api_timeouts"] == candidate["page_timeouts"] == candidate["operation_timeouts"] == 0
    return gates


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--independent-labels", type=Path)
    parser.add_argument("--enforce", action="store_true", help="Fail the candidate if any configured live gate is missed.")
    options = parser.parse_args()
    phases = {key: json.loads(getattr(options, key).read_text()) for key in ("baseline", "candidate")}
    for phase, rows in phases.items():
        if len({http_origin(row["target"]) for row in rows}) < 4:
            parser.error(f"{phase} lacks the four required website attempts")
    rounds = {}
    for phase, rows in phases.items():
        groups = defaultdict(list)
        for row in rows:
            groups[row.get("repetition", 1)].append(row)
        rounds[phase] = dict(groups)

    def fingerprint(rows):
        return Counter((row["target"], json.dumps(row.get("scan_settings"), sort_keys=True)) for row in rows)

    expected = fingerprint(next(iter(rounds["baseline"].values())))
    if any(fingerprint(rows) != expected for groups in rounds.values() for rows in groups.values()):
        parser.error("Each live repetition must have matching website entries and scan settings.")
    results = {
        phase: {
            "metrics": score(rows), "raw": rows,
            "rounds": {number: score(group) for number, group in rounds[phase].items()},
        } for phase, rows in phases.items()
    }
    candidate = results["candidate"]["metrics"]
    gates = release_gates(candidate)
    labels = json.loads(options.independent_labels.read_text()) if options.independent_labels else []
    if labels:
        for phase, rows in phases.items():
            results[phase]["labelled_url_accuracy"] = audit_labelled_urls(rows, labels)
    print(json.dumps({
        "target": TARGET, "live_gates": gates, "independently_checked_urls": labels,
        "request_counter_semantics": {
            "approved_phases": "Outbound request attempts after local policy admission.",
            "historical_pre_policy_budgets": "Older releases could count locally denied requests in the same total.",
        },
        "phases": results,
    }, indent=2))
    if options.enforce and not all(gates.values()):
        raise SystemExit(1)
