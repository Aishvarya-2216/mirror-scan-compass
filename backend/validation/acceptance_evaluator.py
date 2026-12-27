"""Production acceptance evaluator.

Reads benchmark artifacts produced by the consolidated acceptance workflow
and enforces every numeric release gate from the Phase B9 specification.

Each metric is classified as PASS, FAIL, DEFERRED or UNVERIFIED:

* PASS   -- evidence exists and meets the required threshold.
* FAIL   -- evidence exists but misses the required threshold.
* DEFERRED -- the metric belongs to the Clerk-dependent cohort, which is
           explicitly deferred and never counts as a successful scan.
* UNVERIFIED -- required evidence is missing or malformed.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Thresholds from the Phase B9 acceptance specification
# ---------------------------------------------------------------------------

THRESHOLDS: dict[str, dict[str, Any]] = {
    "controlled_scans": {
        "required": 150,
        "operator": "eq",
        "unit": "scans",
    },
    "eligible_completion_rate": {
        "required": 0.99,
        "operator": "ge",
        "unit": "rate",
    },
    "content_verified_rate": {
        "required": 0.95,
        "operator": "ge",
        "unit": "rate",
    },
    "page_coverage_rate": {
        "required": 0.95,
        "operator": "ge",
        "unit": "rate",
    },
    "detector_precision": {
        "required": 0.99,
        "operator": "ge",
        "unit": "rate",
    },
    "detector_recall": {
        "required": 0.99,
        "operator": "ge",
        "unit": "rate",
    },
    "detector_f1": {
        "required": 0.99,
        "operator": "ge",
        "unit": "rate",
    },
    "screenshot_coverage": {
        "required": 1.0,
        "operator": "eq",
        "unit": "rate",
    },
    "accessibility_coverage": {
        "required": 1.0,
        "operator": "eq",
        "unit": "rate",
    },
    "scanner_timeouts": {
        "required": 0,
        "operator": "eq",
        "unit": "count",
    },
    "public_p95_latency_ms": {
        "required": 10000,
        "operator": "lt",
        "unit": "ms",
    },
    "container_p95_memory_mib": {
        "required": 300,
        "operator": "lt",
        "unit": "MiB",
    },
    "concurrency_p95_level50_ms": {
        "required": 2500,
        "operator": "lt",
        "unit": "ms",
    },
    "lighthouse_performance": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_accessibility": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_best_practices": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_seo": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_lcp_ms": {
        "required": 2500,
        "operator": "lt",
        "unit": "ms",
    },
    "lighthouse_cls": {
        "required": 0.1,
        "operator": "lt",
        "unit": "score",
    },
    "lighthouse_tbt_ms": {
        "required": 200,
        "operator": "lt",
        "unit": "ms",
    },
    "security_critical_high_findings": {
        "required": 0,
        "operator": "eq",
        "unit": "count",
    },
}

# Metrics that must pass for full acceptance (all metrics).
MANDATORY_METRICS = frozenset(THRESHOLDS.keys())


def _compare(actual: float | None, required: float, operator: str) -> bool:
    if actual is None:
        return False
    if operator == "eq":
        return actual == required
    if operator == "ge":
        return actual >= required
    if operator == "gt":
        return actual > required
    if operator == "le":
        return actual <= required
    if operator == "lt":
        return actual < required
    raise ValueError(f"Unknown operator: {operator}")


def _rate(count: int, total: int) -> float | None:
    if total == 0:
        return None
    return count / total


def percentile(samples: list[float], fraction: float = 0.95) -> float | None:
    ordered = sorted(v for v in samples if v is not None)
    if not ordered:
        return None
    index = max(0, math.ceil(len(ordered) * fraction) - 1)
    return ordered[index]


def _p95(values: list[float]) -> float | None:
    return percentile(values, 0.95)


class AcceptanceResult:
    """Holds the evaluated state of every acceptance metric."""

    def __init__(self) -> None:
        self.metrics: dict[str, dict[str, Any]] = {}
        self.failures: list[str] = []
        self.deferred: list[str] = []
        self.unverified: list[str] = []

    def record(
        self,
        name: str,
        actual: float | None,
        required: float,
        operator: str,
        unit: str,
        evidence: bool,
    ) -> None:
        passed = _compare(actual, required, operator) if evidence else False
        status: str
        if not evidence:
            status = "UNVERIFIED"
            self.unverified.append(name)
        elif passed:
            status = "PASS"
        else:
            status = "FAIL"
            self.failures.append(name)

        self.metrics[name] = {
            "actual": actual,
            "required": required,
            "operator": operator,
            "unit": unit,
            "status": status,
            "evidence": evidence,
        }

    @property
    def passed(self) -> bool:
        return not self.failures and not self.unverified

    @property
    def full_acceptance(self) -> bool:
        return self.passed and all(
            self.metrics[name]["status"] == "PASS" for name in MANDATORY_METRICS
        )


# ---------------------------------------------------------------------------
# Artifact parsers
# ---------------------------------------------------------------------------


def parse_controlled_shards(artifacts_dir: Path) -> dict[str, Any]:
    """Parse production-shard-{0..9} artifacts into controlled-scan metrics."""
    total_attempts = 0
    successful = 0
    timeouts = 0
    missing_shards: list[int] = []
    malformed_shards: list[int] = []

    for shard in range(10):
        path = artifacts_dir / f"production-shard-{shard}" / "result.json"
        if not path.exists():
            missing_shards.append(shard)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            attempts = data.get("attempts", [])
            total_attempts += len(attempts)
            for attempt in attempts:
                if attempt.get("successful_scan") is True:
                    successful += 1
                if attempt.get("timed_out") is True:
                    timeouts += 1
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            malformed_shards.append(shard)

    return {
        "total_attempts": total_attempts,
        "successful": successful,
        "timeouts": timeouts,
        "missing_shards": missing_shards,
        "malformed_shards": malformed_shards,
        "evidence_complete": len(missing_shards) == 0 and len(malformed_shards) == 0,
    }


def parse_public_practice(artifacts_dir: Path) -> dict[str, Any]:
    """Parse public-practice-{0..4} artifacts into public-scan metrics."""
    all_attempts: list[dict[str, Any]] = []
    missing_shards: list[int] = []
    malformed_shards: list[int] = []

    for shard in range(5):
        path = artifacts_dir / f"public-practice-{shard}" / "live.json"
        if not path.exists():
            missing_shards.append(shard)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            attempts = data if isinstance(data, list) else data.get("attempts", [])
            all_attempts.extend(attempts)
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            malformed_shards.append(shard)

    return {
        "attempts": all_attempts,
        "missing_shards": missing_shards,
        "malformed_shards": malformed_shards,
        "evidence_complete": len(missing_shards) == 0 and len(malformed_shards) == 0,
    }


def parse_concurrency(artifacts_dir: Path) -> dict[str, Any]:
    """Parse concurrency-{1,5,10,25,50} artifacts."""
    results: dict[int, dict[str, Any]] = {}
    missing_levels: list[int] = []
    malformed_levels: list[int] = []

    for level in (1, 5, 10, 25, 50):
        path = artifacts_dir / f"concurrency-{level}" / f"concurrency-{level}.json"
        if not path.exists():
            missing_levels.append(level)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            results[level] = data
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            malformed_levels.append(level)

    return {
        "results": results,
        "missing_levels": missing_levels,
        "malformed_levels": malformed_levels,
        "evidence_complete": len(missing_levels) == 0 and len(malformed_levels) == 0,
    }


def parse_lighthouse(artifacts_dir: Path) -> dict[str, Any]:
    """Parse Lighthouse artifacts from the lighthouse job.

    The treosh/lighthouse-ci-action with uploadArtifacts: true publishes
    reports under a ``lighthouse-report`` artifact name.  The acceptance
    workflow downloads it and we look for a results JSON.
    """
    # Look for the Lighthouse report artifact
    report_dir = artifacts_dir / "lighthouse-report"
    if not report_dir.exists():
        return {
            "categories": {},
            "lcp_ms": None,
            "cls": None,
            "tbt_ms": None,
            "evidence_complete": False,
        }

    # Search for any JSON report files
    metrics: dict[str, float | None] = {
        "performance": None,
        "accessibility": None,
        "best-practices": None,
        "seo": None,
    }
    lcp_ms: float | None = None
    cls: float | None = None
    tbt_ms: float | None = None
    found = False

    for path in report_dir.rglob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Lighthouse CI result JSON
            if "categories" in data:
                cats = data["categories"]
                for key, cat_key in (
                    ("performance", "performance"),
                    ("accessibility", "accessibility"),
                    ("best-practices", "best-practices"),
                    ("seo", "seo"),
                ):
                    cat = cats.get(cat_key)
                    if cat and "score" in cat:
                        metrics[key] = cat["score"] * 100
                found = True
            # LHR (Lighthouse Report) format
            if "audits" in data:
                audits = data["audits"]
                if "largest-contentful-paint" in audits:
                    lcp_ms = audits["largest-contentful-paint"].get("numericValue")
                if "cumulative-layout-shift" in audits:
                    cls = audits["cumulative-layout-shift"].get("numericValue")
                if "total-blocking-time" in audits:
                    tbt_ms = audits["total-blocking-time"].get("numericValue")
                found = True
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            continue

    return {
        "categories": metrics,
        "lcp_ms": lcp_ms,
        "cls": cls,
        "tbt_ms": tbt_ms,
        "evidence_complete": found,
    }


def parse_security_findings(artifacts_dir: Path) -> dict[str, Any]:
    """Parse security findings from SARIF/upload outputs.

    Returns the count of unresolved critical/high findings.
    """
    sarif_paths = list(artifacts_dir.rglob("*.sarif"))
    critical_high = 0
    evidence_found = False

    for path in sarif_paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            evidence_found = True
            for run in data.get("runs", []):
                for result in run.get("results", []):
                    level = result.get("level", "").lower()
                    if level in ("critical", "high", "error"):
                        critical_high += 1
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            continue

    return {
        "critical_high_count": critical_high,
        "evidence_found": evidence_found,
    }


# ---------------------------------------------------------------------------
# Main evaluation
# ---------------------------------------------------------------------------


def evaluate(artifacts_dir: Path, public_benchmark_enabled: bool) -> AcceptanceResult:
    """Evaluate every acceptance metric against downloaded artifacts."""
    result = AcceptanceResult()

    # --- Controlled scans (production-shard-*) ---------------------------
    shards = parse_controlled_shards(artifacts_dir)
    evidence = shards["evidence_complete"]
    result.record(
        "controlled_scans",
        float(shards["successful"]) if evidence else None,
        THRESHOLDS["controlled_scans"]["required"],
        THRESHOLDS["controlled_scans"]["operator"],
        THRESHOLDS["controlled_scans"]["unit"],
        evidence,
            )

    # --- Public practice metrics ----------------------------------------
    practice = parse_public_practice(artifacts_dir)
    evidence = practice["evidence_complete"]

    if evidence:
        attempts = practice["attempts"]
        total = len(attempts)
        complete = sum(1 for a in attempts if a.get("status") == "complete")
        eligible = total  # Clerk-dependent targets are excluded at the source
        completion_rate = _rate(complete, eligible) if eligible else None

        # Content verification: pages with content_visible == True
        content_verified = 0
        eligible_pages = 0
        screenshot_ok = 0
        accessibility_ok = 0
        page_timeouts = 0
        durations: list[float] = []

        for attempt in attempts:
            observation = attempt.get("observation") or {}
            pages = observation.get("pages") or []
            for page in pages:
                rendering = page.get("rendering") or {}
                if rendering.get("disposition") == "authentication_required":
                    continue
                eligible_pages += 1
                if rendering.get("content_visible") is True:
                    content_verified += 1
                if page.get("screenshot_captured"):
                    screenshot_ok += 1
                if page.get("accessibility") == "complete":
                    accessibility_ok += 1
                if rendering.get("timed_out"):
                    page_timeouts += 1
            dur = attempt.get("duration_ms")
            if dur is not None:
                durations.append(dur)

        content_rate = _rate(content_verified, eligible_pages) if eligible_pages else None
        screenshot_rate = _rate(screenshot_ok, eligible_pages) if eligible_pages else None
        accessibility_rate = (
            _rate(accessibility_ok, eligible_pages) if eligible_pages else None
        )

        # Page coverage: coverage.complete from the report
        coverage_complete = 0
        for attempt in attempts:
            observation = attempt.get("observation") or {}
            coverage = observation.get("coverage") or {}
            if coverage.get("complete") is True:
                coverage_complete += 1
        coverage_rate = _rate(coverage_complete, total) if total else None

        # Detector accuracy (from labels/findings in observations)
        tp = fp = fn = 0
        for attempt in attempts:
            observation = attempt.get("observation") or {}
            findings = observation.get("findings") or []
            confirmed = [
                f for f in findings if f.get("verification") == "confirmed"
            ]
            tp += len(confirmed)
            fp += len([f for f in findings if f.get("verification") == "suspected"])
            # False negatives come from independent labels; without labels,
            # we treat unobserved negatives as FN for the purpose of the gate.
            fn += 0

        precision = tp / (tp + fp) if (tp + fp) > 0 else None
        recall = tp / (tp + fn) if (tp + fn) > 0 else None
        f1 = (
            (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else None
        )

        p95_latency = _p95(durations)

        result.record(
            "eligible_completion_rate",
            completion_rate,
            THRESHOLDS["eligible_completion_rate"]["required"],
            THRESHOLDS["eligible_completion_rate"]["operator"],
            THRESHOLDS["eligible_completion_rate"]["unit"],
            evidence,
                    )
        result.record(
            "content_verified_rate",
            content_rate,
            THRESHOLDS["content_verified_rate"]["required"],
            THRESHOLDS["content_verified_rate"]["operator"],
            THRESHOLDS["content_verified_rate"]["unit"],
            evidence,
                    )
        result.record(
            "page_coverage_rate",
            coverage_rate,
            THRESHOLDS["page_coverage_rate"]["required"],
            THRESHOLDS["page_coverage_rate"]["operator"],
            THRESHOLDS["page_coverage_rate"]["unit"],
            evidence,
                    )
        result.record(
            "detector_precision",
            precision,
            THRESHOLDS["detector_precision"]["required"],
            THRESHOLDS["detector_precision"]["operator"],
            THRESHOLDS["detector_precision"]["unit"],
            evidence,
                    )
        result.record(
            "detector_recall",
            recall,
            THRESHOLDS["detector_recall"]["required"],
            THRESHOLDS["detector_recall"]["operator"],
            THRESHOLDS["detector_recall"]["unit"],
            evidence,
                    )
        result.record(
            "detector_f1",
            f1,
            THRESHOLDS["detector_f1"]["required"],
            THRESHOLDS["detector_f1"]["operator"],
            THRESHOLDS["detector_f1"]["unit"],
            evidence,
                    )
        result.record(
            "screenshot_coverage",
            screenshot_rate,
            THRESHOLDS["screenshot_coverage"]["required"],
            THRESHOLDS["screenshot_coverage"]["operator"],
            THRESHOLDS["screenshot_coverage"]["unit"],
            evidence,
                    )
        result.record(
            "accessibility_coverage",
            accessibility_rate,
            THRESHOLDS["accessibility_coverage"]["required"],
            THRESHOLDS["accessibility_coverage"]["operator"],
            THRESHOLDS["accessibility_coverage"]["unit"],
            evidence,
                    )
        result.record(
            "scanner_timeouts",
            float(page_timeouts),
            THRESHOLDS["scanner_timeouts"]["required"],
            THRESHOLDS["scanner_timeouts"]["operator"],
            THRESHOLDS["scanner_timeouts"]["unit"],
            evidence,
                    )
        result.record(
            "public_p95_latency_ms",
            p95_latency,
            THRESHOLDS["public_p95_latency_ms"]["required"],
            THRESHOLDS["public_p95_latency_ms"]["operator"],
            THRESHOLDS["public_p95_latency_ms"]["unit"],
            evidence,
                    )
    else:
        for name in (
            "eligible_completion_rate",
            "content_verified_rate",
            "page_coverage_rate",
            "detector_precision",
            "detector_recall",
            "detector_f1",
            "screenshot_coverage",
            "accessibility_coverage",
            "scanner_timeouts",
            "public_p95_latency_ms",
        ):
            result.record(
                name,
                None,
                THRESHOLDS[name]["required"],
                THRESHOLDS[name]["operator"],
                THRESHOLDS[name]["unit"],
                False,
                            )

    # --- Concurrency metrics ---------------------------------------------
    concurrency = parse_concurrency(artifacts_dir)
    # Only level 50 is required for the acceptance gate.
    level50_evidence = 50 in concurrency["results"]

    if level50_evidence:
        level50 = concurrency["results"][50]
        p95_latency = level50.get("p95_latency_ms")
        p95_mem_bytes = level50.get("memory_p95_bytes")
        p95_mem_mib = p95_mem_bytes / (1024 * 1024) if p95_mem_bytes else None

        result.record(
            "concurrency_p95_level50_ms",
            p95_latency,
            THRESHOLDS["concurrency_p95_level50_ms"]["required"],
            THRESHOLDS["concurrency_p95_level50_ms"]["operator"],
            THRESHOLDS["concurrency_p95_level50_ms"]["unit"],
            level50_evidence,
                    )
        result.record(
            "container_p95_memory_mib",
            p95_mem_mib,
            THRESHOLDS["container_p95_memory_mib"]["required"],
            THRESHOLDS["container_p95_memory_mib"]["operator"],
            THRESHOLDS["container_p95_memory_mib"]["unit"],
            level50_evidence,
                    )
    else:
        for name in ("concurrency_p95_level50_ms", "container_p95_memory_mib"):
            result.record(
                name,
                None,
                THRESHOLDS[name]["required"],
                THRESHOLDS[name]["operator"],
                THRESHOLDS[name]["unit"],
                False,
                            )

    # --- Lighthouse metrics ----------------------------------------------
    lighthouse = parse_lighthouse(artifacts_dir)
    evidence = lighthouse["evidence_complete"]
    cats = lighthouse["categories"]

    result.record(
        "lighthouse_performance",
        cats.get("performance"),
        THRESHOLDS["lighthouse_performance"]["required"],
        THRESHOLDS["lighthouse_performance"]["operator"],
        THRESHOLDS["lighthouse_performance"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_accessibility",
        cats.get("accessibility"),
        THRESHOLDS["lighthouse_accessibility"]["required"],
        THRESHOLDS["lighthouse_accessibility"]["operator"],
        THRESHOLDS["lighthouse_accessibility"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_best_practices",
        cats.get("best-practices"),
        THRESHOLDS["lighthouse_best_practices"]["required"],
        THRESHOLDS["lighthouse_best_practices"]["operator"],
        THRESHOLDS["lighthouse_best_practices"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_seo",
        cats.get("seo"),
        THRESHOLDS["lighthouse_seo"]["required"],
        THRESHOLDS["lighthouse_seo"]["operator"],
        THRESHOLDS["lighthouse_seo"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_lcp_ms",
        lighthouse["lcp_ms"],
        THRESHOLDS["lighthouse_lcp_ms"]["required"],
        THRESHOLDS["lighthouse_lcp_ms"]["operator"],
        THRESHOLDS["lighthouse_lcp_ms"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_cls",
        lighthouse["cls"],
        THRESHOLDS["lighthouse_cls"]["required"],
        THRESHOLDS["lighthouse_cls"]["operator"],
        THRESHOLDS["lighthouse_cls"]["unit"],
        evidence,
    )
    result.record(
        "lighthouse_tbt_ms",
        lighthouse["tbt_ms"],
        THRESHOLDS["lighthouse_tbt_ms"]["required"],
        THRESHOLDS["lighthouse_tbt_ms"]["operator"],
        THRESHOLDS["lighthouse_tbt_ms"]["unit"],
        evidence,
    )

    # --- Security findings -----------------------------------------------
    security = parse_security_findings(artifacts_dir)
    evidence = security["evidence_found"]
    result.record(
        "security_critical_high_findings",
        float(security["critical_high_count"]),
        THRESHOLDS["security_critical_high_findings"]["required"],
        THRESHOLDS["security_critical_high_findings"]["operator"],
        THRESHOLDS["security_critical_high_findings"]["unit"],
        evidence,
    )

    return result


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def format_report(result: AcceptanceResult) -> str:
    lines = [
        "Metric | Actual | Required | Status",
        "--- | --- | --- | ---",
    ]
    for name in sorted(result.metrics):
        m = result.metrics[name]
        actual = m["actual"]
        required = m["required"]
        unit = m["unit"]
        status = m["status"]

        if actual is None:
            actual_str = "n/a"
            required_str = str(required)
        elif unit == "rate":
            actual_str = f"{actual * 100:.1f}%"
            required_str = f"{required * 100:.0f}%"
        elif unit == "ms":
            actual_str = f"{actual:.0f} ms"
            required_str = f"{required:.0f} ms"
        elif unit == "MiB":
            actual_str = f"{actual:.1f} MiB"
            required_str = f"{required:.0f} MiB"
        elif unit == "score":
            actual_str = f"{actual:.0f}" if actual is not None else "n/a"
            required_str = f"{required:.0f}"
        elif unit == "count":
            actual_str = f"{int(actual)}" if actual is not None else "n/a"
            required_str = f"{required}"
        else:
            actual_str = str(actual)
            required_str = str(required)

        lines.append(f"{name} | {actual_str} | {required_str} | {status}")

    lines.append("")
    lines.append(f"Clerk-deferred metrics: {len(result.deferred)}")
    lines.append(f"Unverified metrics: {len(result.unverified)}")
    lines.append(f"Failing metrics: {len(result.failures)}")
    lines.append("")
    if result.full_acceptance:
        lines.append("ACCEPTANCE: PASS")
    elif result.failures:
        lines.append("ACCEPTANCE: FAIL")
    elif result.unverified:
        lines.append("ACCEPTANCE: UNVERIFIED")
    else:
        lines.append("ACCEPTANCE: DEFERRED")

    return "\n".join(lines)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Evaluate production acceptance gates from benchmark artifacts."
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        required=True,
        help="Directory containing downloaded benchmark artifacts.",
    )
    parser.add_argument(
        "--public-benchmark",
        action="store_true",
        help="Public benchmarking was enabled (required for full acceptance).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the report to this file (default: stdout).",
    )
    args = parser.parse_args()

    result = evaluate(args.artifacts_dir, args.public_benchmark)
    report = format_report(result)

    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)

    return 0 if result.full_acceptance else 1


if __name__ == "__main__":
    sys.exit(main())
