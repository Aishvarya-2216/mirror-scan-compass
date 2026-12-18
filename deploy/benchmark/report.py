"""Aggregate actual benchmark shards and compare two frozen workloads."""

import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path

from suite import AXE_LABELS, FRAMEWORKS, NATIVE_LABELS, PROFILES, SITES, expected_routes

REPETITIONS = 3
TARGET = 0.95


def distribution(values):
    ordered = sorted(value for value in values if value is not None)
    if not ordered:
        return None
    return {
        key: ordered[max(0, ceil(len(ordered) * quantile) - 1)]
        for key, quantile in (("p50", 0.50), ("p95", 0.95), ("max", 1))
    }


def rate(passed, total):
    return {"passed": passed, "total": total, "rate": passed / total if total else None}


def detection(attempts, signals):
    decisions = Counter(tp=0, fp=0, fn=0)
    errors = []
    for row in attempts:
        for output, labels in signals:
            reference = set(row[labels])
            detected = set(row.get(output, []))
            decisions.update(tp=len(reference & detected), fp=len(detected - reference), fn=len(reference - detected))
            if detected != reference:
                errors.append({
                    "site": row["site"], "repetition": row["repetition"], "signal": output,
                    "false_positives": sorted(detected - reference), "false_negatives": sorted(reference - detected),
                })
    tp, fp, fn = (decisions[key] for key in ("tp", "fp", "fn"))
    return {
        **decisions, "precision": rate(tp, tp + fp)["rate"], "recall": rate(tp, tp + fn)["rate"],
        "f1": rate(2 * tp, 2 * tp + fp + fn)["rate"], "errors": errors,
    }


def measure(attempts):
    checks = ("successful_scan", "render_complete", "screenshots_complete", "coverage_complete",
              "accessibility_complete", "timed_out", "api_report")
    summary = {key: rate(sum(bool(row.get(key)) for row in attempts), len(attempts)) for key in checks}
    expected = [(row, route) for row in attempts for route in expected_routes(row["profile"])]
    pages = [row.get("pages", {}).get(route, {}) for row, route in expected]
    summary["pages"] = {
        "screenshots": rate(sum(bool(page.get("screenshot")) for page in pages), len(pages)),
        "accessibility": rate(sum(page.get("accessibility") == "complete" for page in pages), len(pages)),
        "rendering": rate(sum(page.get("render") == "settled" and bool(page.get("title_matches")) for page in pages), len(pages)),
        "correctly_scanned": rate(sum(
            any(node["route"] == route and node["state"] == "scanned"
                and node["status"] == expected_routes(row["profile"])[route]
                for node in row.get("graph", []))
            for row, route in expected
        ), len(pages)),
    }
    summary["api_status"] = dict(Counter(str(row.get("api_status") or "no response") for row in attempts))
    summary["root_http_status"] = dict(Counter(str(row.get("target_http_status") or "unavailable") for row in attempts))
    summary["page_http_status"] = dict(Counter(str(page.get("http_status") or "unavailable") for page in pages))
    summary["duration_ms"] = distribution(row["duration_ms"] for row in attempts)
    summary["memory_sampled_peak_bytes"] = distribution(row.get("memory_sampled_peak_bytes") for row in attempts)
    summary["memory_measured"] = sum(row.get("memory_sampled_peak_bytes") is not None for row in attempts)
    summary["timed_out_stages"] = dict(Counter(
        entry["stage"] for row in attempts for entry in row.get("timings", []) if entry["outcome"] == "timeout"
    ))
    native = ("confirmed", "native_labels")
    axe = ("axe_findings", "axe_labels")
    summary["detection"] = {
        "confirmed_native": detection(attempts, [native]), "axe": detection(attempts, [axe]),
        "combined": detection(attempts, [native, axe]),
    }
    return summary


def load(folder):
    shards = [json.loads(path.read_text()) for path in sorted(folder.rglob("result.json"))]
    if not shards:
        raise ValueError(f"No benchmark result.json files in {folder}")
    first = shards[0]
    if sorted(shard["shard"] for shard in shards) != list(range(first["shards"])):
        raise ValueError(f"Missing or duplicate shards in {folder}")
    for shard in shards:
        for field in ("revision", "shards", "configuration", "memory_scope"):
            if shard[field] != first[field]:
                raise ValueError(f"Mixed benchmark {field} in {folder}")
    attempts = sorted((row for shard in shards for row in shard["attempts"]), key=lambda row: (row["site"], row["repetition"]))
    observed = [(row["site"], row["repetition"]) for row in attempts]
    planned = sorted((site, repetition) for site in SITES for repetition in range(1, REPETITIONS + 1))
    if observed != planned:
        raise ValueError(f"Expected exactly {len(planned)} unique fixture runs in {folder}, found {len(observed)}")
    for row in attempts:
        framework, profile = SITES[row["site"]]
        if (row["framework"], row["profile"], row["native_labels"], row["axe_labels"]) != (
            framework, profile, NATIVE_LABELS.get(profile, []), AXE_LABELS.get(profile, []),
        ):
            raise ValueError(f"Unexpected fixture labels for {row['site']}")
    totals = measure(attempts)
    scored = {"successful_scan": totals["successful_scan"]["rate"], "screenshots": totals["screenshots_complete"]["rate"]}
    for signal, score in totals["detection"].items():
        scored[f"{signal}_precision"] = score["precision"]
        scored[f"{signal}_recall"] = score["recall"]
    return {
        "revision": first["revision"], "configuration": first["configuration"], "memory_scope": first["memory_scope"],
        "sites": len(SITES), "repetitions": REPETITIONS, "summary": totals, "thresholds": scored,
        "meets_thresholds": all(score is not None and score >= TARGET for score in scored.values()),
        "frameworks": {item: measure([r for r in attempts if r["framework"] == item]) for item in FRAMEWORKS},
        "profiles": {item: measure([r for r in attempts if r["profile"] == item]) for item in PROFILES},
        "attempts": attempts,
    }


def percent(value):
    return "—" if value is None else f"{value:.2%}"


def format_rate(metric):
    return f"{metric['passed']}/{metric['total']} ({percent(metric['rate'])})"


def format_distribution(values, scale, unit):
    if not values:
        return "—"
    return " / ".join(f"{values[key] / scale:.2f}" for key in ("p50", "p95", "max")) + f" {unit}"


def markdown(phases):
    titles = list(phases)
    divider = ["---"] * len(titles)
    lines = [
        "# MIRROR production scanner benchmark", "",
        "The suite covers 50 controlled HTTPS sites across React, Vue, Preact, Lit and Alpine. It uses three runs per site, a desktop viewport, a 30-second maximum requested render wait, axe, and three pages across at most two link levels. Each phase includes 450 expected page observations.",
        "",
        "A scan succeeds when all expected routes appear in the complete graph with the expected HTTP status, have settled rendering and the fixture-ready title, and produce valid screenshot bytes and completed axe audits. The expected broken-link documents return HTTP 404.",
        "",
        "Detection counts use unique confirmed categories or axe rules per scan against frozen fixture labels. Missing reports contribute false negatives where labels exist. The combined score counts native and axe signals separately. Memory is a sampled scanner-cgroup peak per request. Screenshot reliability uses scans with valid image signatures on every expected page.",
        "",
        "| Metric | " + " | ".join(titles) + " |",
        "| --- | " + " | ".join(divider) + " |",
    ]

    def metric(label, values):
        lines.append("| " + " | ".join([label, *map(str, values)]) + " |")

    metric("Revision", [phase["revision"][:12] for phase in phases.values()])
    summaries = [phase["summary"] for phase in phases.values()]
    for key, label in (
        ("api_report", "Scanner API reports"), ("successful_scan", "Successful scans"),
        ("render_complete", "All routes rendered"), ("screenshots_complete", "All screenshots captured"),
        ("coverage_complete", "Complete route graphs"), ("accessibility_complete", "All axe audits completed"),
        ("timed_out", "Scans with a timeout"),
    ):
        metric(label, [format_rate(summary[key]) for summary in summaries])
    for key in ("correctly_scanned", "rendering", "screenshots", "accessibility"):
        labels = {"correctly_scanned": "Expected routes scanned with correct HTTP status",
                  "rendering": "Expected pages rendered", "screenshots": "Expected page screenshots captured",
                  "accessibility": "Expected page axe audits completed"}
        metric(labels[key], [format_rate(summary["pages"][key]) for summary in summaries])
    for key, label in (("api_status", "Scanner HTTP statuses"), ("page_http_status", "Document HTTP statuses"),
                       ("timed_out_stages", "Timeout events by stage")):
        metric(label, [", ".join(f"`{name}` × {count}" for name, count in sorted(summary[key].items())) or "None"
                       for summary in summaries])
    metric("Scan duration p50 / p95 / max", [format_distribution(summary["duration_ms"], 1000, "s") for summary in summaries])
    metric("Scanner memory p50 / p95 / max", [
        format_distribution(summary["memory_sampled_peak_bytes"], 1024 ** 2, "MiB") for summary in summaries
    ])
    metric("Memory samples available", [summary["memory_measured"] for summary in summaries])
    for signal, label in (("confirmed_native", "Confirmed native"), ("axe", "Axe"), ("combined", "Combined")):
        scores = [summary["detection"][signal] for summary in summaries]
        metric(f"{label} precision / recall / F1", [" / ".join(percent(score[key]) for key in ("precision", "recall", "f1"))
                                                     for score in scores])
        metric(f"{label} TP / FP / FN", [" / ".join(str(score[key]) for key in ("tp", "fp", "fn")) for score in scores])
    metric("Meets every 95% threshold", ["Yes" if phase["meets_thresholds"] else "No" for phase in phases.values()])

    if len(phases) == 2:
        baseline, candidate = phases.values()
        lines += ["", "## Candidate change", "",
                  "| Acceptance metric | Percentage points |", "| --- | ---: |"]
        for name, after in candidate["thresholds"].items():
            before = baseline["thresholds"][name]
            change = "—" if before is None or after is None else f"{100 * (after - before):+.2f}"
            metric(name.replace("_", " "), [change])

    for name, phase in phases.items():
        lines += ["", f"## {name} cohorts", "", "| Framework | Complete scans | Screenshots | Confirmed precision | Confirmed recall |",
                  "| --- | --- | --- | --- | --- |"]
        for framework, summary in phase["frameworks"].items():
            native = summary["detection"]["confirmed_native"]
            metric(framework, [format_rate(summary["successful_scan"]), format_rate(summary["screenshots_complete"]),
                               percent(native["precision"]), percent(native["recall"])])
        errors = phase["summary"]["detection"]["combined"]["errors"]
        incomplete = [row for row in phase["attempts"] if not row.get("successful_scan")]
        if incomplete or errors:
            lines += ["", "### Observed incomplete scans and label mismatches", ""]
            for profile in PROFILES:
                scans = [row for row in incomplete if row["profile"] == profile]
                mismatches = [error for error in errors if SITES[error["site"]][1] == profile]
                if scans or mismatches:
                    causes = Counter(reason for row in scans for reason in (
                        [row["failure"]] if row.get("failure") else [
                            label for key, label in (("render_complete", "incomplete rendering"),
                                                    ("screenshots_complete", "missing screenshot"),
                                                    ("coverage_complete", "incomplete route graph"),
                                                    ("accessibility_complete", "incomplete axe audit"))
                            if not row.get(key)
                        ]
                    ))
                    evidence = ", ".join(f"{reason} × {count}" for reason, count in sorted(causes.items()))
                    lines.append(f"- **{profile}** — {len(scans)} incomplete scans, {len(mismatches)} detection mismatches."
                                 + (f" Observed {evidence}." if evidence else ""))
    lines += ["", "The companion JSON contains every attempt, including per-route evidence, label mismatches and sanitized operation timings.",
              "This benchmark covers controlled sites on a production-equivalent Compose deployment. Azure and third-party websites require separate measured validation.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Directory containing complete baseline shards.")
    parser.add_argument("--candidate", type=Path, help="Directory containing complete candidate shards.")
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    parser.add_argument("--enforce", action="store_true", help="Return failure when the latest complete phase misses a threshold.")
    args = parser.parse_args()
    phases = {"Baseline": load(args.baseline)}
    if args.candidate:
        phases["Candidate"] = load(args.candidate)
        if phases["Candidate"]["configuration"] != phases["Baseline"]["configuration"]:
            parser.error("Baseline and candidate must use the same scan settings.")
    args.json.write_text(json.dumps({"target": TARGET, "phases": phases}, indent=2) + "\n")
    args.markdown.write_text(markdown(phases))
    return int(args.enforce and not list(phases.values())[-1]["meets_thresholds"])


if __name__ == "__main__":
    raise SystemExit(main())
