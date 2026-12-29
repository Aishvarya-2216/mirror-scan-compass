"""Production acceptance evaluator.

Reads benchmark artifacts produced by the consolidated acceptance workflow
and enforces every numeric release gate from the Phase B9 specification.

Each metric is classified as PASS, FAIL, DEFERRED or UNVERIFIED:

* PASS   -- evidence exists and meets the required threshold.
* FAIL   -- evidence exists but misses the required threshold.
* DEFERRED -- the metric belongs to the Clerk-dependent cohort, which is
           explicitly deferred and never counts as a successful scan.
* UNVERIFIED -- required evidence is missing, malformed, or provenance
           cannot be verified.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Thresholds from the Phase B9 acceptance specification
# ---------------------------------------------------------------------------

THRESHOLDS: dict[str, dict[str, Any]] = {
    "controlled_scans": {
        "required": 150,
        "operator": "eq",
        "unit": "count",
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
    "lighthouse_desktop_performance": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_desktop_accessibility": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_desktop_best_practices": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_desktop_seo": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_desktop_lcp_ms": {
        "required": 2500,
        "operator": "lt",
        "unit": "ms",
    },
    "lighthouse_desktop_cls": {
        "required": 0.1,
        "operator": "lt",
        "unit": "score",
    },
    "lighthouse_desktop_tbt_ms": {
        "required": 200,
        "operator": "lt",
        "unit": "ms",
    },
    "lighthouse_mobile_performance": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_mobile_accessibility": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_mobile_best_practices": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_mobile_seo": {
        "required": 95,
        "operator": "ge",
        "unit": "score",
    },
    "lighthouse_mobile_lcp_ms": {
        "required": 2500,
        "operator": "lt",
        "unit": "ms",
    },
    "lighthouse_mobile_cls": {
        "required": 0.1,
        "operator": "lt",
        "unit": "score",
    },
    "lighthouse_mobile_tbt_ms": {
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

# Metrics belonging to the Clerk-dependent cohort.  These are evaluated
# from evidence but are not counted toward full acceptance; they remain
# DEFERRED by policy regardless of measured results.
CLERK_DEFERRED_METRICS = frozenset(
    {
        "controlled_scans",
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
        "container_p95_memory_mib",
        "concurrency_p95_level50_ms",
    }
)

# Metrics that must pass for full acceptance (non-deferred metrics).
MANDATORY_METRICS = frozenset(
    {
        "lighthouse_desktop_performance",
        "lighthouse_desktop_accessibility",
        "lighthouse_desktop_best_practices",
        "lighthouse_desktop_seo",
        "lighthouse_desktop_lcp_ms",
        "lighthouse_desktop_cls",
        "lighthouse_desktop_tbt_ms",
        "lighthouse_mobile_performance",
        "lighthouse_mobile_accessibility",
        "lighthouse_mobile_best_practices",
        "lighthouse_mobile_seo",
        "lighthouse_mobile_lcp_ms",
        "lighthouse_mobile_cls",
        "lighthouse_mobile_tbt_ms",
        "security_critical_high_findings",
    }
)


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


class AcceptanceResult:
    """Holds the evaluated state of every acceptance metric."""

    def __init__(self) -> None:
        self.metrics: dict[str, dict[str, Any]] = {}
        self.failures: list[str] = []
        self.deferred: list[str] = []
        self.unverified: list[str] = []
        self.provenance_errors: list[str] = []
        # Metrics that must PASS for full acceptance.  The Lighthouse and
        # security gates are always mandatory; a selected clean cohort adds
        # its own independently evaluated metrics to this set.
        self.required_metrics: set[str] = set(MANDATORY_METRICS)

    def record(
        self,
        name: str,
        actual: float | None,
        required: float,
        operator: str,
        unit: str,
        evidence: bool,
        clerk_deferred: bool = False,
        defer_when_missing: bool = False,
    ) -> None:
        passed = _compare(actual, required, operator) if evidence else False
        status: str
        if not evidence:
            if clerk_deferred and defer_when_missing:
                # Clerk-cohort metric whose optional evidence (e.g. independent
                # detector labels) is simply absent: defer rather than block.
                status = "DEFERRED"
                self.deferred.append(name)
            else:
                status = "UNVERIFIED"
                self.unverified.append(name)
        elif clerk_deferred:
            status = "DEFERRED"
            self.deferred.append(name)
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
            self.metrics.get(name, {}).get("status") == "PASS"
            for name in self.required_metrics
        )


# ---------------------------------------------------------------------------
# Artifact parsers with provenance verification
# ---------------------------------------------------------------------------


def parse_controlled_shards(
    artifacts_dir: Path, commit_sha: str | None
) -> dict[str, Any]:
    """Parse production-shard-{0..9} artifacts into controlled-scan metrics.

    Verifies that every shard exists, has a valid schema, and its revision
    matches the current commit SHA.
    """
    total_attempts = 0
    successful = 0
    timeouts = 0
    missing_shards: list[int] = []
    malformed_shards: list[int] = []
    provenance_errors: list[str] = []

    for shard in range(10):
        path = artifacts_dir / f"production-shard-{shard}" / "result.json"
        if not path.exists():
            missing_shards.append(shard)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Schema validation
            if "attempts" not in data or not isinstance(data["attempts"], list):
                malformed_shards.append(shard)
                continue
            if "revision" not in data:
                malformed_shards.append(shard)
                continue
            # Provenance: revision must match commit SHA
            if commit_sha is not None and data["revision"] != commit_sha:
                provenance_errors.append(
                    f"production-shard-{shard}: revision {data['revision']} != {commit_sha}"
                )
            attempts = data["attempts"]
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
        "provenance_errors": provenance_errors,
        "evidence_complete": (
            len(missing_shards) == 0
            and len(malformed_shards) == 0
            and len(provenance_errors) == 0
        ),
    }


def parse_public_practice(
    artifacts_dir: Path, commit_sha: str | None
) -> dict[str, Any]:
    """Parse public-practice-{0..4} artifacts into public-scan metrics.

    Each shard contains a live.json with a list of attempts.  Each attempt
    includes device, scanner_peak_bytes, duration_ms, status, and observation.
    """
    all_attempts: list[dict[str, Any]] = []
    missing_shards: list[int] = []
    malformed_shards: list[int] = []
    provenance_errors: list[str] = []

    for shard in range(5):
        path = artifacts_dir / f"public-practice-{shard}" / "live.json"
        if not path.exists():
            missing_shards.append(shard)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            attempts = data if isinstance(data, list) else data.get("attempts", [])
            for attempt in attempts:
                if not isinstance(attempt, dict):
                    continue
                # Schema validation
                required_keys = {"target", "status", "device"}
                if not required_keys.issubset(attempt.keys()):
                    continue
                all_attempts.append(attempt)
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            malformed_shards.append(shard)

    return {
        "attempts": all_attempts,
        "missing_shards": missing_shards,
        "malformed_shards": malformed_shards,
        "provenance_errors": provenance_errors,
        "evidence_complete": len(missing_shards) == 0 and len(malformed_shards) == 0,
    }


# Pages whose disposition or resource evidence shows an active policy or
# authentication restriction.  Mirrors deploy/benchmark/score_live.py so the
# evaluator classifies live.json artifacts the same way the benchmark does.
_RESTRICTED_RESOURCE_KINDS = frozenset(
    {"approval_required", "policy_restricted", "scanner_limit"}
)


def _restricted_page(page: dict[str, Any]) -> bool:
    rendering = page.get("rendering") or {}
    if rendering.get("disposition") == "policy_restricted":
        return True
    evidence = rendering.get("resource_evidence") or []
    if evidence:
        return any(issue.get("kind") in _RESTRICTED_RESOURCE_KINDS for issue in evidence)
    return any(
        request.get("policy_blocked")
        for request in page.get("failed_requests") or []
    )


def _attempt_status(attempt: dict[str, Any]) -> str:
    """Derive a scan status from a live.json attempt when it lacks one.

    `live.py` rows carry api_status and observation but no status field, so the
    status is derived with the same rules as the score_live scorer.
    """
    explicit = attempt.get("status")
    if isinstance(explicit, str) and explicit:
        return explicit

    observation = attempt.get("observation") or {}
    pages = observation.get("pages") or []
    if not pages or attempt.get("api_status") != 200:
        return "failed"

    first = pages[0]
    first_rendering = first.get("rendering") or {}
    if (
        first_rendering.get("disposition") == "authentication_required"
        or first.get("http_status") == 401
    ):
        return "authentication_required"
    if any(_restricted_page(page) for page in pages):
        return "policy_restricted"
    coverage = observation.get("coverage") or {}
    complete = bool(coverage.get("complete"))
    for page in pages:
        rendering = page.get("rendering") or {}
        status_code = page.get("http_status")
        if not (
            isinstance(status_code, int)
            and 200 <= status_code < 300
            and rendering.get("status") == "settled"
            and rendering.get("content_visible") is True
            and page.get("screenshot_captured")
            and page.get("accessibility") == "complete"
        ):
            complete = False
            break
    return "complete" if complete else "incomplete"


def parse_clean_cohort(
    artifacts_dir: Path, cohort: str
) -> dict[str, Any]:
    """Parse a clean cohort artifact ("clean-public" or "clean-api").

    Each cohort is uploaded as a single artifact (authorized-live-clean-public
    or authorized-live-clean-api) whose live.json is a list of attempts.  The
    two cohorts are independent: neither may satisfy the other's metrics.
    """
    path = artifacts_dir / cohort / "live.json"
    if not path.exists():
        return {
            "attempts": [],
            "missing": True,
            "malformed": False,
            "evidence_complete": False,
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {
            "attempts": [],
            "missing": False,
            "malformed": True,
            "evidence_complete": False,
        }
    raw_attempts = data if isinstance(data, list) else data.get("attempts", [])
    if not isinstance(raw_attempts, list):
        return {
            "attempts": [],
            "missing": False,
            "malformed": True,
            "evidence_complete": False,
        }
    attempts: list[dict[str, Any]] = []
    for raw in raw_attempts:
        if not isinstance(raw, dict):
            continue
        if not {"target", "device"}.issubset(raw.keys()):
            continue
        attempt = dict(raw)
        attempt["status"] = _attempt_status(attempt)
        attempts.append(attempt)
    return {
        "attempts": attempts,
        "missing": False,
        "malformed": False,
        "evidence_complete": len(attempts) > 0,
    }


def _browser_cohort_metrics(attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute rendered-browser-page cohort metrics from live attempts.

    Only rendered browser pages are counted.  HTTP/JSON API attempts are never
    passed here.
    """
    total = len(attempts)

    complete = sum(1 for a in attempts if a.get("status") == "complete")
    auth_required = sum(
        1 for a in attempts if a.get("status") == "authentication_required"
    )
    eligible = total - auth_required
    completion_rate = _rate(complete, eligible) if eligible else None

    content_verified = 0
    eligible_pages = 0
    screenshot_ok = 0
    accessibility_ok = 0
    page_timeouts = 0
    durations: list[float] = []
    scanner_peak_bytes_list: list[float] = []

    for attempt in attempts:
        observation = attempt.get("observation") or {}
        pages = observation.get("pages") or []
        for page in pages:
            rendering = page.get("rendering") or {}
            disposition = rendering.get("disposition")
            if disposition == "authentication_required":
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

        if attempt.get("timed_out"):
            page_timeouts += 1

        dur = attempt.get("duration_ms")
        if dur is not None:
            durations.append(dur)

        mem = attempt.get("scanner_peak_bytes")
        if (
            isinstance(mem, (int, float))
            and not isinstance(mem, bool)
            and mem >= 0
        ):
            scanner_peak_bytes_list.append(float(mem))

    content_rate = (
        _rate(content_verified, eligible_pages) if eligible_pages else None
    )
    screenshot_rate = (
        _rate(screenshot_ok, eligible_pages) if eligible_pages else None
    )
    accessibility_rate = (
        _rate(accessibility_ok, eligible_pages) if eligible_pages else None
    )

    coverage_complete = 0
    for attempt in attempts:
        observation = attempt.get("observation") or {}
        coverage = observation.get("coverage") or {}
        if coverage.get("complete") is True:
            coverage_complete += 1
    coverage_rate = _rate(coverage_complete, total) if total else None

    p95_latency = percentile(durations)
    p95_mem_bytes = percentile(scanner_peak_bytes_list)
    p95_mem_mib = p95_mem_bytes / (1024 * 1024) if p95_mem_bytes else None

    return {
        "eligible_completion_rate": completion_rate,
        "content_verified_rate": content_rate,
        "page_coverage_rate": coverage_rate,
        "screenshot_coverage": screenshot_rate,
        "accessibility_coverage": accessibility_rate,
        "scanner_timeouts": float(page_timeouts),
        "public_p95_latency_ms": p95_latency,
        "container_p95_memory_mib": p95_mem_mib,
        "attempts": attempts,
    }


def _api_cohort_metrics(attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute non-rendered API/JSON cohort metrics.

    API responses are not rendered browser pages.  Only the transport and
    resource bounds apply: latency, memory and timeouts.  Page-level metrics
    (content, screenshots, accessibility, coverage) are never derived from API
    attempts.
    """
    timeouts = 0
    durations: list[float] = []
    scanner_peak_bytes_list: list[float] = []

    for attempt in attempts:
        api_status = attempt.get("api_status")
        if api_status == 504:
            timeouts += 1
        if attempt.get("error") in {"ReadTimeout", "TimeoutError", "ConnectTimeout"}:
            timeouts += 1
        observation = attempt.get("observation") or {}
        timings = observation.get("timings") or []
        if isinstance(timings, list):
            timeouts += sum(
                1
                for stage in timings
                if isinstance(stage, dict) and stage.get("outcome") == "timeout"
            )

        dur = attempt.get("duration_ms")
        if dur is not None:
            durations.append(dur)

        mem = attempt.get("scanner_peak_bytes")
        if (
            isinstance(mem, (int, float))
            and not isinstance(mem, bool)
            and mem >= 0
        ):
            scanner_peak_bytes_list.append(float(mem))

    p95_latency = percentile(durations)
    p95_mem_bytes = percentile(scanner_peak_bytes_list)
    p95_mem_mib = p95_mem_bytes / (1024 * 1024) if p95_mem_bytes else None

    return {
        "scanner_timeouts": float(timeouts),
        "public_p95_latency_ms": p95_latency,
        "container_p95_memory_mib": p95_mem_mib,
        "attempts": attempts,
    }


def _record_cohort_metrics(
    result: AcceptanceResult,
    prefix: str,
    metrics: dict[str, Any],
    evidence: bool,
) -> None:
    """Record a cohort's independently evaluated metrics.

    Every metric keeps the acceptance threshold of its unprefixed name.  A
    cohort's metrics are required for full acceptance only when that cohort is
    selected.
    """
    for name, actual in metrics.items():
        if name == "attempts":
            continue
        threshold = THRESHOLDS[name]
        metric_name = f"{prefix}{name}"
        result.record(
            metric_name,
            actual,
            threshold["required"],
            threshold["operator"],
            threshold["unit"],
            evidence and actual is not None,
        )
        result.required_metrics.add(metric_name)


def parse_concurrency(
    artifacts_dir: Path, commit_sha: str | None
) -> dict[str, Any]:
    """Parse concurrency-{1,5,10,25,50} artifacts."""
    results: dict[int, dict[str, Any]] = {}
    missing_levels: list[int] = []
    malformed_levels: list[int] = []
    provenance_errors: list[str] = []

    for level in (1, 5, 10, 25, 50):
        path = artifacts_dir / f"concurrency-{level}" / f"concurrency-{level}.json"
        if not path.exists():
            missing_levels.append(level)
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            required_keys = {"concurrency", "p95_latency_ms"}
            if not required_keys.issubset(data.keys()):
                malformed_levels.append(level)
                continue
            # Provenance: revision must match commit SHA
            if commit_sha is not None and "revision" in data and data["revision"] != commit_sha:
                provenance_errors.append(
                    f"concurrency-{level}: revision {data['revision']} != {commit_sha}"
                )
            results[level] = data
        except (json.JSONDecodeError, KeyError, TypeError, OSError):
            malformed_levels.append(level)

    return {
        "results": results,
        "missing_levels": missing_levels,
        "malformed_levels": malformed_levels,
        "provenance_errors": provenance_errors,
        "evidence_complete": len(missing_levels) == 0 and len(malformed_levels) == 0,
    }


def parse_lighthouse_report(
    report_dir: Path, device: str
) -> dict[str, Any]:
    """Parse a Lighthouse report for a specific device profile.

    Returns categories, LCP, CLS, TBT, and whether evidence is complete.
    """
    if not report_dir.exists():
        return {
            "device": device,
            "categories": {},
            "lcp_ms": None,
            "cls": None,
            "tbt_ms": None,
            "evidence_complete": False,
        }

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
                for cat_key in ("performance", "accessibility", "best-practices", "seo"):
                    cat = cats.get(cat_key)
                    if cat and "score" in cat:
                        metrics[cat_key] = cat["score"] * 100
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
        "device": device,
        "categories": metrics,
        "lcp_ms": lcp_ms,
        "cls": cls,
        "tbt_ms": tbt_ms,
        "evidence_complete": found,
    }


def parse_security_findings(
    artifacts_dir: Path
) -> dict[str, Any]:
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
# Detector accuracy from independent labels
# ---------------------------------------------------------------------------


def load_independent_labels(labels_path: Path | None) -> list[dict[str, Any]]:
    """Load independent detector labels from a JSON file.

    Each label has: target, url, kind, independent_defect.
    Returns empty list if file is missing or invalid.
    """
    if labels_path is None or not labels_path.exists():
        return []
    try:
        data = json.loads(labels_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            # Legacy format: convert dict of name -> {expected: [...]}
            labels = []
            for name, info in data.items():
                expected = info.get("expected", [])
                for exp in expected:
                    labels.append({
                        "target": name,
                        "url": name,
                        "kind": exp,
                        "independent_defect": True,
                    })
            return labels
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return []


def compute_detector_accuracy(
    attempts: list[dict[str, Any]], labels: list[dict[str, Any]]
) -> dict[str, float | None]:
    """Compute precision, recall, F1 from actual TP/FP/FN using independent labels.

    Matches labels to attempts by target URL.  A predicted defect is a
    confirmed finding or suspected resource evidence matching the label URL.
    """
    if not labels:
        return {"precision": None, "recall": None, "f1": None}

    tp = 0
    fp = 0
    fn = 0

    # Index attempts by target for label matching
    attempts_by_target: dict[str, list[dict[str, Any]]] = {}
    for attempt in attempts:
        target = attempt.get("target", "")
        attempts_by_target.setdefault(target, []).append(attempt)

    for label in labels:
        target = label["target"]
        label_url = label["url"]
        independent_defect = bool(label.get("independent_defect", True))

        # Find matching attempts for this target
        matching = attempts_by_target.get(target, [])
        if not matching:
            # No scan data for this target → cannot evaluate
            if independent_defect:
                fn += 1
            continue

        # Check each matching attempt for a prediction
        predicted = False
        observed = False
        for attempt in matching:
            observation = attempt.get("observation") or {}
            pages = observation.get("pages") or []
            findings = observation.get("findings") or []

            # Predicted: confirmed finding or suspected resource evidence at label URL
            confirmed = any(
                f.get("verification") == "confirmed"
                and f.get("url") == label_url
                for f in findings
            )
            suspected = any(
                issue.get("kind") == "target_defect"
                and issue.get("url") == label_url
                for page in pages
                for issue in page.get("rendering", {}).get("resource_evidence", [])
            )
            if confirmed or suspected:
                predicted = True

            # Observed: page at label URL was actually scanned
            if any(page.get("url") == label_url for page in pages):
                observed = True

        if independent_defect:
            if predicted:
                tp += 1
            else:
                fn += 1
        else:
            if predicted:
                fp += 1
            elif not observed:
                # True negative: no defect and not observed
                pass

    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (
        (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else None
    )

    return {"precision": precision, "recall": recall, "f1": f1}


# ---------------------------------------------------------------------------
# Main evaluation
# ---------------------------------------------------------------------------


def evaluate(
    artifacts_dir: Path,
    commit_sha: str | None,
    public_benchmark_enabled: bool,
    independent_labels_path: Path | None = None,
    clean_public: bool = False,
    clean_api: bool = False,
    owner_permission: bool = False,
) -> AcceptanceResult:
    """Evaluate every acceptance metric against downloaded artifacts.

    Cohort selection:

    * Legacy/full benchmark (no clean cohort, or owner_permission /
      public_benchmark enabled): the 10 controlled shards (and the public
      practice shards when public_benchmark is enabled) are required.
    * Clean-public only: the clean public browser cohort is evaluated from
      authorized-live-clean-public; legacy controlled shards are NOT required
      and public_benchmark is not required.
    * Clean-API only: the clean API/JSON cohort is evaluated from
      authorized-live-clean-api; browser benchmark artifacts are NOT required
      and API results never count as rendered browser pages.
    * Combined clean-public + clean-API: both cohorts are required and
      evaluated independently against the same thresholds.

    Lighthouse, security and the mandatory process gates remain required in
    every cohort selection.
    """
    result = AcceptanceResult()

    clean_only = clean_public or clean_api
    legacy = public_benchmark_enabled or owner_permission or not clean_only

    # --- Controlled scans (production-shard-*) ---------------------------
    shards = parse_controlled_shards(artifacts_dir, commit_sha)
    if legacy:
        result.provenance_errors.extend(shards["provenance_errors"])
        evidence = shards["evidence_complete"]
    else:
        # Clean-only runs never produce the legacy controlled shards; missing
        # shards must not fail a clean cohort, and any stray shard cannot
        # supply evidence for it.
        evidence = False

    result.record(
        "controlled_scans",
        float(shards["successful"]) if evidence else None,
        THRESHOLDS["controlled_scans"]["required"],
        THRESHOLDS["controlled_scans"]["operator"],
        THRESHOLDS["controlled_scans"]["unit"],
        evidence,
        clerk_deferred=True,
        defer_when_missing=not legacy,
    )

    # --- Public practice metrics ----------------------------------------
    practice = parse_public_practice(artifacts_dir, commit_sha)
    if public_benchmark_enabled:
        result.provenance_errors.extend(practice["provenance_errors"])
    evidence = practice["evidence_complete"]

    if evidence and public_benchmark_enabled:
        attempts = practice["attempts"]
        cohort = _browser_cohort_metrics(attempts)
        completion_rate = cohort["eligible_completion_rate"]
        content_rate = cohort["content_verified_rate"]
        coverage_rate = cohort["page_coverage_rate"]
        screenshot_rate = cohort["screenshot_coverage"]
        accessibility_rate = cohort["accessibility_coverage"]
        total_timeouts = int(cohort["scanner_timeouts"])
        p95_latency = cohort["public_p95_latency_ms"]
        p95_mem_mib = cohort["container_p95_memory_mib"]

        # Detector accuracy from independent labels
        labels = load_independent_labels(independent_labels_path)
        accuracy = compute_detector_accuracy(attempts, labels)

        result.record(
            "eligible_completion_rate",
            completion_rate,
            THRESHOLDS["eligible_completion_rate"]["required"],
            THRESHOLDS["eligible_completion_rate"]["operator"],
            THRESHOLDS["eligible_completion_rate"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "content_verified_rate",
            content_rate,
            THRESHOLDS["content_verified_rate"]["required"],
            THRESHOLDS["content_verified_rate"]["operator"],
            THRESHOLDS["content_verified_rate"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "page_coverage_rate",
            coverage_rate,
            THRESHOLDS["page_coverage_rate"]["required"],
            THRESHOLDS["page_coverage_rate"]["operator"],
            THRESHOLDS["page_coverage_rate"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "detector_precision",
            accuracy["precision"],
            THRESHOLDS["detector_precision"]["required"],
            THRESHOLDS["detector_precision"]["operator"],
            THRESHOLDS["detector_precision"]["unit"],
            evidence and len(labels) > 0,
            clerk_deferred=True,
            defer_when_missing=True,
        )
        result.record(
            "detector_recall",
            accuracy["recall"],
            THRESHOLDS["detector_recall"]["required"],
            THRESHOLDS["detector_recall"]["operator"],
            THRESHOLDS["detector_recall"]["unit"],
            evidence and len(labels) > 0,
            clerk_deferred=True,
            defer_when_missing=True,
        )
        result.record(
            "detector_f1",
            accuracy["f1"],
            THRESHOLDS["detector_f1"]["required"],
            THRESHOLDS["detector_f1"]["operator"],
            THRESHOLDS["detector_f1"]["unit"],
            evidence and len(labels) > 0,
            clerk_deferred=True,
            defer_when_missing=True,
        )
        result.record(
            "screenshot_coverage",
            screenshot_rate,
            THRESHOLDS["screenshot_coverage"]["required"],
            THRESHOLDS["screenshot_coverage"]["operator"],
            THRESHOLDS["screenshot_coverage"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "accessibility_coverage",
            accessibility_rate,
            THRESHOLDS["accessibility_coverage"]["required"],
            THRESHOLDS["accessibility_coverage"]["operator"],
            THRESHOLDS["accessibility_coverage"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        # Total timeouts: page-level + scan-level
        result.record(
            "scanner_timeouts",
            float(total_timeouts),
            THRESHOLDS["scanner_timeouts"]["required"],
            THRESHOLDS["scanner_timeouts"]["operator"],
            THRESHOLDS["scanner_timeouts"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "public_p95_latency_ms",
            p95_latency,
            THRESHOLDS["public_p95_latency_ms"]["required"],
            THRESHOLDS["public_p95_latency_ms"]["operator"],
            THRESHOLDS["public_p95_latency_ms"]["unit"],
            evidence,
            clerk_deferred=True,
        )
        result.record(
            "container_p95_memory_mib",
            p95_mem_mib,
            THRESHOLDS["container_p95_memory_mib"]["required"],
            THRESHOLDS["container_p95_memory_mib"]["operator"],
            THRESHOLDS["container_p95_memory_mib"]["unit"],
            evidence and p95_mem_mib is not None,
            clerk_deferred=True,
        )
    else:
        # Public-practice evidence is only required when public_benchmark is
        # enabled.  When it is disabled it stays Clerk-deferred (unmeasured,
        # never counted as a pass); when enabled but missing, evidence is
        # UNVERIFIED and blocks acceptance.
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
            "container_p95_memory_mib",
        ):
            result.record(
                name,
                None,
                THRESHOLDS[name]["required"],
                THRESHOLDS[name]["operator"],
                THRESHOLDS[name]["unit"],
                False,
                clerk_deferred=True,
                defer_when_missing=not public_benchmark_enabled,
            )

    # --- Clean public browser cohort (authorized-live-clean-public) -------
    # Independently evaluated from its own artifact; it never borrows evidence
    # from the legacy controlled shards, the public-practice shards or the API
    # cohort.
    if clean_public:
        public_cohort = parse_clean_cohort(artifacts_dir, "clean-public")
        public_metrics = _browser_cohort_metrics(public_cohort["attempts"])
        _record_cohort_metrics(
            result,
            "clean_public_",
            public_metrics,
            public_cohort["evidence_complete"],
        )

    # --- Clean API/JSON cohort (authorized-live-clean-api) ----------------
    # Independently evaluated; its attempts are HTTP/JSON evidence and never
    # count as rendered browser pages.
    if clean_api:
        api_cohort = parse_clean_cohort(artifacts_dir, "clean-api")
        api_metrics = _api_cohort_metrics(api_cohort["attempts"])
        _record_cohort_metrics(
            result,
            "clean_api_",
            api_metrics,
            api_cohort["evidence_complete"],
        )

    # --- Concurrency metrics (level 50 latency only) ---------------------
    concurrency = parse_concurrency(artifacts_dir, commit_sha)
    result.provenance_errors.extend(concurrency["provenance_errors"])
    level50_evidence = 50 in concurrency["results"]

    if level50_evidence:
        level50 = concurrency["results"][50]
        p95_latency = level50.get("p95_latency_ms")

        result.record(
            "concurrency_p95_level50_ms",
            p95_latency,
            THRESHOLDS["concurrency_p95_level50_ms"]["required"],
            THRESHOLDS["concurrency_p95_level50_ms"]["operator"],
            THRESHOLDS["concurrency_p95_level50_ms"]["unit"],
            level50_evidence,
            clerk_deferred=True,
        )

    # --- Lighthouse metrics (separate desktop and mobile) ----------------
    for device in ("desktop", "mobile"):
        lh = parse_lighthouse_report(
            artifacts_dir / f"lighthouse-{device}", device
        )
        evidence = lh["evidence_complete"]
        cats = lh["categories"]

        prefix = f"lighthouse_{device}"
        result.record(
            f"{prefix}_performance",
            cats.get("performance"),
            THRESHOLDS[f"{prefix}_performance"]["required"],
            THRESHOLDS[f"{prefix}_performance"]["operator"],
            THRESHOLDS[f"{prefix}_performance"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_accessibility",
            cats.get("accessibility"),
            THRESHOLDS[f"{prefix}_accessibility"]["required"],
            THRESHOLDS[f"{prefix}_accessibility"]["operator"],
            THRESHOLDS[f"{prefix}_accessibility"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_best_practices",
            cats.get("best-practices"),
            THRESHOLDS[f"{prefix}_best_practices"]["required"],
            THRESHOLDS[f"{prefix}_best_practices"]["operator"],
            THRESHOLDS[f"{prefix}_best_practices"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_seo",
            cats.get("seo"),
            THRESHOLDS[f"{prefix}_seo"]["required"],
            THRESHOLDS[f"{prefix}_seo"]["operator"],
            THRESHOLDS[f"{prefix}_seo"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_lcp_ms",
            lh["lcp_ms"],
            THRESHOLDS[f"{prefix}_lcp_ms"]["required"],
            THRESHOLDS[f"{prefix}_lcp_ms"]["operator"],
            THRESHOLDS[f"{prefix}_lcp_ms"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_cls",
            lh["cls"],
            THRESHOLDS[f"{prefix}_cls"]["required"],
            THRESHOLDS[f"{prefix}_cls"]["operator"],
            THRESHOLDS[f"{prefix}_cls"]["unit"],
            evidence,
        )
        result.record(
            f"{prefix}_tbt_ms",
            lh["tbt_ms"],
            THRESHOLDS[f"{prefix}_tbt_ms"]["required"],
            THRESHOLDS[f"{prefix}_tbt_ms"]["operator"],
            THRESHOLDS[f"{prefix}_tbt_ms"]["unit"],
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

    if result.provenance_errors:
        for err in result.provenance_errors:
            result.unverified.append(f"provenance: {err}")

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
            if actual is None:
                actual_str = "n/a"
            else:
                # Show up to 2 decimals, strip trailing zeros (CLS needs decimals,
                # Lighthouse category scores are integers like 96)
                actual_str = f"{actual:.2f}".rstrip("0").rstrip(".")
            required_str = f"{required:.2f}".rstrip("0").rstrip(".")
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
    if result.provenance_errors:
        lines.append(f"Provenance errors: {len(result.provenance_errors)}")
        for err in result.provenance_errors:
            lines.append(f"  - {err}")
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
        "--commit-sha",
        type=str,
        default=None,
        help="Expected commit SHA for artifact provenance verification.",
    )
    parser.add_argument(
        "--public-benchmark",
        action="store_true",
        help="Public benchmarking was enabled (required for full acceptance).",
    )
    parser.add_argument(
        "--clean-public",
        action="store_true",
        help="Evaluate the clean public browser cohort from authorized-live-clean-public.",
    )
    parser.add_argument(
        "--clean-api",
        action="store_true",
        help="Evaluate the clean API/JSON cohort from authorized-live-clean-api (never rendered pages).",
    )
    parser.add_argument(
        "--owner-permission",
        action="store_true",
        help="The owner-authorized legacy cohort was enabled.",
    )
    parser.add_argument(
        "--independent-labels",
        type=Path,
        default=None,
        help="Path to independent detector labels JSON file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the report to this file (default: stdout).",
    )
    args = parser.parse_args()

    result = evaluate(
        args.artifacts_dir,
        args.commit_sha,
        args.public_benchmark,
        args.independent_labels,
        clean_public=args.clean_public,
        clean_api=args.clean_api,
        owner_permission=args.owner_permission,
    )
    report = format_report(result)

    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)

    return 0 if result.full_acceptance else 1


if __name__ == "__main__":
    sys.exit(main())
