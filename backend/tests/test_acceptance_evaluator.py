"""Regression tests for the production acceptance evaluator.

Covers:
- Wrong workflow run or commit (provenance mismatch)
- Missing and duplicate artifacts
- False negatives in detector accuracy
- Wrong memory source (concurrency vs public-practice)
- Missing Lighthouse profile (desktop or mobile)
- Malformed and empty evidence
- Threshold boundary values
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from validation.acceptance_evaluator import (  # noqa: E402
    AcceptanceResult,
    THRESHOLDS,
    _compare,
    _rate,
    percentile,
    compute_detector_accuracy,
    evaluate,
    format_report,
    load_independent_labels,
    parse_controlled_shards,
    parse_concurrency,
    parse_lighthouse_report,
    parse_public_practice,
    parse_security_findings,
)


class TempArtifacts:
    """Helper to create a temporary artifacts directory structure."""

    def __init__(self, tmp_path: Path):
        self.root = tmp_path / "artifacts"
        self.root.mkdir(parents=True)

    def shard(
        self,
        index: int,
        attempts: list[dict],
        revision: str = "abc123",
        malformed: bool = False,
    ) -> Path:
        d = self.root / f"production-shard-{index}"
        d.mkdir(parents=True)
        data = {
            "revision": revision,
            "shard": index,
            "shards": 10,
            "attempts": attempts,
        }
        if malformed:
            (d / "result.json").write_text("{invalid json", encoding="utf-8")
        else:
            (d / "result.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def practice(
        self,
        index: int,
        attempts: list[dict],
        malformed: bool = False,
    ) -> Path:
        d = self.root / f"public-practice-{index}"
        d.mkdir(parents=True)
        if malformed:
            (d / "live.json").write_text("{invalid json", encoding="utf-8")
        else:
            (d / "live.json").write_text(json.dumps(attempts), encoding="utf-8")
        return d

    def concurrency(
        self,
        level: int,
        data: dict,
        malformed: bool = False,
    ) -> Path:
        d = self.root / f"concurrency-{level}"
        d.mkdir(parents=True)
        if malformed:
            (d / f"concurrency-{level}.json").write_text("{invalid", encoding="utf-8")
        else:
            (d / f"concurrency-{level}.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def lighthouse_report(
        self,
        device: str,
        data: dict,
        malformed: bool = False,
    ) -> Path:
        d = self.root / f"lighthouse-{device}"
        d.mkdir(parents=True)
        if malformed:
            (d / "report.json").write_text("{invalid", encoding="utf-8")
        else:
            (d / "report.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def sarif(self, data: dict) -> Path:
        d = self.root / "security"
        d.mkdir(parents=True)
        (d / "results.sarif").write_text(json.dumps(data), encoding="utf-8")
        return d

    def clean_public(self, attempts: list[dict], malformed: bool = False) -> Path:
        d = self.root / "clean-public"
        d.mkdir(parents=True)
        if malformed:
            (d / "live.json").write_text("{invalid json", encoding="utf-8")
        else:
            (d / "live.json").write_text(json.dumps(attempts), encoding="utf-8")
        return d

    def clean_api(self, attempts: list[dict], malformed: bool = False) -> Path:
        d = self.root / "clean-api"
        d.mkdir(parents=True)
        if malformed:
            (d / "live.json").write_text("{invalid json", encoding="utf-8")
        else:
            (d / "live.json").write_text(json.dumps(attempts), encoding="utf-8")
        return d


def make_controlled_attempt(successful: bool = True, timed_out: bool = False) -> dict:
    return {
        "site": "example.com",
        "api_status": 200,
        "successful_scan": successful,
        "timed_out": timed_out,
        "duration_ms": 1000,
    }


def make_public_attempt(
    status: str = "complete",
    content_visible: bool = True,
    screenshot: bool = True,
    accessibility: str = "complete",
    timed_out: bool = False,
    duration_ms: int = 1000,
    coverage_complete: bool = True,
    scanner_peak_bytes: int | None = 200 * 1024 * 1024,
    findings: list[dict] | None = None,
    device: str = "desktop",
) -> dict:
    return {
        "target": "https://example.com/",
        "status": status,
        "duration_ms": duration_ms,
        "api_status": 200,
        "device": device,
        "scanner_peak_bytes": scanner_peak_bytes,
        "observation": {
            "pages": [
                {
                    "url": "https://example.com/",
                    "http_status": 200,
                    "rendering": {
                        "disposition": None,
                        "content_visible": content_visible,
                        "timed_out": timed_out,
                    },
                    "screenshot_captured": screenshot,
                    "accessibility": accessibility,
                }
            ],
            "coverage": {"complete": coverage_complete},
            "findings": findings or [],
        },
    }


def make_lighthouse_report(
    performance: float = 0.96,
    accessibility: float = 0.97,
    best_practices: float = 0.98,
    seo: float = 0.99,
    lcp_ms: float = 2000,
    cls: float = 0.05,
    tbt_ms: float = 150,
) -> dict:
    return {
        "categories": {
            "performance": {"score": performance},
            "accessibility": {"score": accessibility},
            "best-practices": {"score": best_practices},
            "seo": {"score": seo},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": lcp_ms},
            "cumulative-layout-shift": {"numericValue": cls},
            "total-blocking-time": {"numericValue": tbt_ms},
        },
    }


def test_rate():
    assert _rate(0, 0) is None
    assert _rate(5, 10) == 0.5
    assert _rate(10, 10) == 1.0


def test_percentile():
    assert percentile([]) is None
    assert percentile([100, 200, 300, 400, 500]) == 500
    assert percentile([1000]) == 1000
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.95) == 10


def test_compare():
    assert _compare(100, 100, "eq") is True
    assert _compare(99, 100, "eq") is False
    assert _compare(0.99, 0.99, "ge") is True
    assert _compare(0.98, 0.99, "ge") is False
    assert _compare(5000, 10000, "lt") is True
    assert _compare(10000, 10000, "lt") is False
    assert _compare(None, 100, "eq") is False


# ---------------------------------------------------------------------------
# Provenance tests
# ---------------------------------------------------------------------------

def test_commit_sha_mismatch_is_unverified(tmp_path):
    """Artifacts from a different commit SHA must be rejected."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="different-sha")

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"
    assert len(result.provenance_errors) > 0


def test_commit_sha_match_is_verified(tmp_path):
    """Artifacts with matching commit SHA pass provenance."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"


def test_missing_shard_is_unverified(tmp_path):
    """Missing any of the 10 controlled shards makes evidence incomplete."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(9):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"


def test_malformed_shard_is_unverified(tmp_path):
    """Malformed JSON in a shard makes evidence incomplete."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(9):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    artifacts.shard(9, [], revision="abc123", malformed=True)

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"


def test_missing_public_practice_shard_unverified(tmp_path):
    """Missing any public-practice shard makes evidence incomplete."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(4):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["eligible_completion_rate"]["status"] == "UNVERIFIED"


def test_malformed_public_practice_shard_unverified(tmp_path):
    """Malformed public-practice shard makes evidence incomplete."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(4):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.practice(4, [], malformed=True)

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["eligible_completion_rate"]["status"] == "UNVERIFIED"


# ---------------------------------------------------------------------------
# Detector accuracy tests
# ---------------------------------------------------------------------------

def test_detector_accuracy_with_false_negatives(tmp_path):
    """FN > 0 must reduce recall and F1 below threshold."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    # 5 shards × public practice, all complete but with missed detections
    # One label expects a defect, but no confirmed finding exists → FN
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps([
        {"target": "https://example.com/", "url": "https://example.com/broken", "kind": "broken_link", "independent_defect": True}
    ]))

    for i in range(5):
        # No confirmed findings → FN for the label
        artifacts.practice(i, [make_public_attempt(findings=[]) for _ in range(16)])

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=True,
        independent_labels_path=labels_path,
    )
    assert result.metrics["detector_recall"]["status"] == "DEFERRED"
    assert result.metrics["detector_f1"]["status"] == "DEFERRED"
    # False negatives reduce recall below threshold
    assert result.metrics["detector_recall"]["actual"] is not None
    assert result.metrics["detector_recall"]["actual"] < 0.99
    assert result.metrics["detector_f1"]["actual"] is not None
    assert result.metrics["detector_f1"]["actual"] < 0.99


def test_detector_accuracy_missing_labels_deferred(tmp_path):
    """Missing independent labels → DEFERRED (Clerk cohort), not a false block."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        confirmed = {"verification": "confirmed", "category": "broken_link", "url": "https://example.com/"}
        artifacts.practice(i, [make_public_attempt(findings=[confirmed]) for _ in range(16)])

    # No --independent-labels provided: detector metrics are Clerk-cohort and
    # unmeasured, so they defer rather than block acceptance.
    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=True,
        independent_labels_path=None,
    )
    assert result.metrics["detector_precision"]["status"] == "DEFERRED"
    assert result.metrics["detector_recall"]["status"] == "DEFERRED"
    assert result.metrics["detector_f1"]["status"] == "DEFERRED"
    assert "detector_precision" not in result.unverified
    assert "detector_recall" not in result.unverified
    assert "detector_f1" not in result.unverified


def test_detector_accuracy_tp_fp_fn_calculation(tmp_path):
    """Verify TP/FP/FN calculation from actual predictions vs labels."""
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps([
        {"target": "https://example.com/", "url": "https://example.com/broken", "kind": "broken_link", "independent_defect": True},
        {"target": "https://other.com/", "url": "https://other.com/ok", "kind": "none", "independent_defect": False},
    ]))

    # Attempt 1: confirmed finding at broken URL → TP
    attempt1 = make_public_attempt()
    attempt1["target"] = "https://example.com/"
    attempt1["observation"]["pages"][0]["rendering"]["resource_evidence"] = [
        {"kind": "target_defect", "url": "https://example.com/broken", "count": 1}
    ]
    attempt1["observation"]["findings"] = [
        {"verification": "confirmed", "category": "broken_link", "url": "https://example.com/broken"}
    ]

    # Attempt 2: suspected finding at ok URL → FP (label says no defect)
    attempt2 = make_public_attempt()
    attempt2["target"] = "https://other.com/"
    attempt2["observation"]["pages"][0]["rendering"]["resource_evidence"] = [
        {"kind": "target_defect", "url": "https://other.com/ok", "count": 1}
    ]
    attempts = [attempt1, attempt2]

    accuracy = compute_detector_accuracy(attempts, json.loads(labels_path.read_text()))
    # TP=1 (example.com/broken confirmed), FP=1 (other.com/ok suspected but label says no defect)
    # FN=0 (example.com/broken was predicted)
    assert accuracy["precision"] == 0.5, f"precision={accuracy['precision']}"
    assert accuracy["recall"] == 1.0, f"recall={accuracy['recall']}"


def test_load_independent_labels_missing_file(tmp_path):
    """Missing labels file returns empty list."""
    labels = load_independent_labels(tmp_path / "nonexistent.json")
    assert labels == []


def test_load_independent_labels_dict_format(tmp_path):
    """Legacy dict format labels are converted."""
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps({
        "shop": {"expected": ["obstructed_control"]},
        "store": {"expected": []},
    }))
    labels = load_independent_labels(labels_path)
    assert len(labels) == 1
    assert labels[0]["kind"] == "obstructed_control"
    assert labels[0]["independent_defect"] is True


# ---------------------------------------------------------------------------
# Memory gate tests
# ---------------------------------------------------------------------------

def test_memory_from_public_practice_not_concurrency(tmp_path):
    """Container memory P95 must come from public-practice scanner_peak_bytes,
    NOT from concurrency-level-50 memory_p95_bytes."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt(scanner_peak_bytes=200 * 1024 * 1024) for _ in range(16)])
    # Concurrency level 50 has huge memory (should be ignored)
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 900 * 1024 * 1024,  # way above 300 MiB
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # Memory should be from public-practice (200 MiB), not concurrency (900 MiB)
    assert result.metrics["container_p95_memory_mib"]["actual"] is not None
    assert result.metrics["container_p95_memory_mib"]["actual"] < 300


def test_invalid_memory_telemetry_fails(tmp_path):
    """Invalid scanner_peak_bytes (string/negative) is treated as missing → UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        # Mix of invalid values: string and negative number.
        attempts = [make_public_attempt(scanner_peak_bytes="not-a-number") for _ in range(8)] + \
                   [make_public_attempt(scanner_peak_bytes=-5) for _ in range(8)]
        artifacts.practice(i, attempts)

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["container_p95_memory_mib"]["status"] == "UNVERIFIED"
    assert result.metrics["container_p95_memory_mib"]["actual"] is None


def test_valid_memory_telemetry_converts_bytes_to_mib(tmp_path):
    """Valid scanner_peak_bytes (bytes) is converted to MiB correctly."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt(scanner_peak_bytes=200 * 1024 * 1024) for _ in range(16)])
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # 200 MiB
    assert result.metrics["container_p95_memory_mib"]["actual"] is not None
    assert abs(result.metrics["container_p95_memory_mib"]["actual"] - 200.0) < 0.01


# ---------------------------------------------------------------------------
# Lighthouse tests
# ---------------------------------------------------------------------------

def test_missing_lighthouse_desktop_profile_unverified(tmp_path):
    """Missing desktop Lighthouse report → all desktop metrics UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    # Only mobile report, no desktop
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["lighthouse_desktop_performance"]["status"] == "UNVERIFIED"
    assert result.metrics["lighthouse_mobile_performance"]["status"] == "PASS"


def test_missing_lighthouse_mobile_profile_unverified(tmp_path):
    """Missing mobile Lighthouse report → all mobile metrics UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["lighthouse_mobile_performance"]["status"] == "UNVERIFIED"
    assert result.metrics["lighthouse_desktop_performance"]["status"] == "PASS"


# ---------------------------------------------------------------------------
# Scan quality tests
# ---------------------------------------------------------------------------

def test_completion_from_real_scan_results(tmp_path):
    """Completion rate computed from status == 'complete', not assumed."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    # Only 50% complete out of eligible
    attempts = []
    for i in range(8):
        attempts.append(make_public_attempt(status="complete"))
    for i in range(8):
        attempts.append(make_public_attempt(status="incomplete"))
    artifacts.practice(0, attempts)
    for i in range(1, 5):
        artifacts.practice(i, [])

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # 8 complete / 16 eligible = 50% < 99% → DEFERRED (clerk-dependent)
    assert result.metrics["eligible_completion_rate"]["status"] == "DEFERRED"
    assert result.metrics["eligible_completion_rate"]["actual"] is not None
    assert result.metrics["eligible_completion_rate"]["actual"] < 0.99


def test_page_coverage_correct_denominator(tmp_path):
    """Page coverage uses total attempts as denominator, not eligible pages."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    # All attempts complete with coverage, but only half have coverage.complete=True
    attempts = []
    for i in range(8):
        attempts.append(make_public_attempt(coverage_complete=True))
    for i in range(8):
        attempts.append(make_public_attempt(coverage_complete=False))
    artifacts.practice(0, attempts)
    for i in range(1, 5):
        artifacts.practice(i, [])

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # 8/16 = 50% coverage → DEFERRED (clerk-dependent)
    assert result.metrics["page_coverage_rate"]["status"] == "DEFERRED"
    assert result.metrics["page_coverage_rate"]["actual"] is not None
    assert result.metrics["page_coverage_rate"]["actual"] < 0.95


def test_scan_and_page_level_timeouts(tmp_path):
    """Both scan-level and page-level timeouts counted toward zero-timeout gate."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    # One attempt with scan-level timeout
    attempts = [make_public_attempt(timed_out=True)]
    for i in range(15):
        attempts.append(make_public_attempt(timed_out=False))
    artifacts.practice(0, attempts)
    for i in range(1, 5):
        artifacts.practice(i, [])

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # 1 timeout > 0 → DEFERRED (clerk-dependent)
    assert result.metrics["scanner_timeouts"]["status"] == "DEFERRED"
    assert result.metrics["scanner_timeouts"]["actual"] is not None
    assert result.metrics["scanner_timeouts"]["actual"] > 0


def test_clerk_deferred_never_counts_as_pass(tmp_path):
    """Clerk-deferred metrics are DEFERRED even when evidence passes."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        confirmed = {"verification": "confirmed", "category": "broken_link"}
        artifacts.practice(i, [make_public_attempt(findings=[confirmed]) for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # Controlled scans should be DEFERRED, not PASS
    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"


# ---------------------------------------------------------------------------
# Threshold boundary tests
# ---------------------------------------------------------------------------

def test_controlled_scans_exactly_150_passes(tmp_path):
    """150/150 controlled scans passes (boundary)."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"
    assert result.metrics["controlled_scans"]["actual"] == 150.0


def test_controlled_scans_149_fails(tmp_path):
    """149/150 controlled scans fails (but is DEFERRED as clerk-dependent)."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(9):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    artifacts.shard(9, [make_controlled_attempt(True) for _ in range(14)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"
    assert result.metrics["controlled_scans"]["actual"] == 149.0


def test_latency_exactly_10000ms_fails(tmp_path):
    """P95 latency exactly 10000ms fails (< means strictly less than)."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    # All attempts at exactly 10000ms → P95 = 10000ms → FAIL (< 10000)
    attempts = [make_public_attempt(duration_ms=10000) for _ in range(16)]
    artifacts.practice(0, attempts)
    for i in range(1, 5):
        artifacts.practice(i, [])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # P95 = 10000ms → DEFERRED (clerk-dependent), but actual shows it fails threshold
    assert result.metrics["public_p95_latency_ms"]["status"] == "DEFERRED"
    assert result.metrics["public_p95_latency_ms"]["actual"] is not None
    assert result.metrics["public_p95_latency_ms"]["actual"] >= 10000


def test_latency_9999ms_passes(tmp_path):
    """P95 latency 9999ms passes (< 10000)."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    attempts = [make_public_attempt(duration_ms=9999) for _ in range(16)]
    artifacts.practice(0, attempts)
    for i in range(1, 5):
        artifacts.practice(i, [])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # P95 = 9999ms → DEFERRED (clerk-dependent), but actual passes threshold
    assert result.metrics["public_p95_latency_ms"]["status"] == "DEFERRED"
    assert result.metrics["public_p95_latency_ms"]["actual"] is not None
    assert result.metrics["public_p95_latency_ms"]["actual"] < 10000


# ---------------------------------------------------------------------------
# Malformed/empty evidence
# ---------------------------------------------------------------------------

def test_empty_artifacts_all_unverified(tmp_path):
    """No artifacts at all → everything UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # All metrics should be UNVERIFIED (no evidence)
    for name in result.metrics:
        assert result.metrics[name]["status"] == "UNVERIFIED", f"{name}: {result.metrics[name]['status']}"
    assert result.passed is False


def test_malformed_lighthouse_report_unverified(tmp_path):
    """Malformed Lighthouse JSON → UNVERIFIED for that profile."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", {}, malformed=True)
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["lighthouse_desktop_performance"]["status"] == "UNVERIFIED"
    assert result.metrics["lighthouse_mobile_performance"]["status"] == "PASS"


def test_security_sarif_missing_unverified(tmp_path):
    """Missing SARIF file → security findings UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    # No SARIF artifact

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    assert result.metrics["security_critical_high_findings"]["status"] == "UNVERIFIED"


# ---------------------------------------------------------------------------
# Full acceptance test
# ---------------------------------------------------------------------------

def test_all_pass_full_acceptance(tmp_path):
    """All metrics pass → full acceptance."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")

    confirmed = {"verification": "confirmed", "category": "broken_link", "url": "https://example.com/"}
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps([
        {"target": "https://example.com/", "url": "https://example.com/", "kind": "broken_link", "independent_defect": True}
    ]))

    for i in range(5):
        artifacts.practice(i, [make_public_attempt(findings=[confirmed]) for _ in range(16)])

    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=True,
        independent_labels_path=labels_path,
    )

    # Mandatory metrics must PASS
    for name in ("lighthouse_desktop_performance", "lighthouse_desktop_accessibility",
                 "lighthouse_desktop_best_practices", "lighthouse_desktop_seo",
                 "lighthouse_desktop_lcp_ms", "lighthouse_desktop_cls", "lighthouse_desktop_tbt_ms",
                 "lighthouse_mobile_performance", "lighthouse_mobile_accessibility",
                 "lighthouse_mobile_best_practices", "lighthouse_mobile_seo",
                 "lighthouse_mobile_lcp_ms", "lighthouse_mobile_cls", "lighthouse_mobile_tbt_ms",
                 "security_critical_high_findings"):
        assert result.metrics[name]["status"] == "PASS", f"{name}: {result.metrics[name]['status']}"

    # Deferred metrics can be PASS but don't count toward full acceptance
    assert result.passed is True
    assert result.full_acceptance is True


def test_format_report_contains_table(tmp_path):
    artifacts = TempArtifacts(tmp_path)
    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    report = format_report(result)
    assert "Metric | Actual | Required | Status" in report
    assert "ACCEPTANCE:" in report
# ---------------------------------------------------------------------------
# Clean cohort acceptance combinations
# ---------------------------------------------------------------------------


def make_live_attempt(
    target: str = "https://demo.playwright.dev/todomvc/",
    *,
    status: str | None = None,
    api_status: int = 200,
    duration_ms: int = 1000,
    scanner_peak_bytes: int | None = 200 * 1024 * 1024,
    coverage_complete: bool = True,
    page_status: int = 200,
    rendering: dict | None = None,
    screenshot: bool = True,
    accessibility: str = "complete",
    error: str | None = None,
) -> dict:
    """A live.json attempt in the shape written by deploy/benchmark/live.py.

    live.py rows carry api_status and observation but no status field; the
    evaluator derives the status the same way score_live does.
    """
    render = {
        "disposition": None,
        "status": "settled",
        "content_visible": True,
        "timed_out": False,
    }
    if rendering:
        render.update(rendering)
    pages = [
        {
            "url": target,
            "route_url": target,
            "http_status": page_status,
            "title": "Target",
            "rendering": render,
            "screenshot_captured": screenshot,
            "accessibility": accessibility,
        }
    ]
    row = {
        "target": target,
        "repetition": 1,
        "device": "desktop",
        "api_status": api_status,
        "duration_ms": duration_ms,
        "scanner_peak_bytes": scanner_peak_bytes,
        "observation": {"pages": pages, "coverage": {"complete": coverage_complete}, "findings": []},
    }
    if status is not None:
        row["status"] = status
    if error is not None:
        row["error"] = error
    return row


def make_api_attempt(
    target: str = "https://httpbin.org/",
    *,
    api_status: int = 200,
    duration_ms: int = 800,
    scanner_peak_bytes: int | None = 150 * 1024 * 1024,
    error: str | None = None,
    timings: list[dict] | None = None,
) -> dict:
    """A live.json attempt for the HTTP/JSON API cohort (not a rendered page)."""
    row = {
        "target": target,
        "repetition": 1,
        "device": "desktop",
        "api_status": api_status,
        "duration_ms": duration_ms,
        "scanner_peak_bytes": scanner_peak_bytes,
        "observation": {
            # JSON responses: no HTML rendering, no screenshot, no accessibility audit.
            "pages": [
                {
                    "url": target,
                    "http_status": api_status,
                    "rendering": {"disposition": "policy_restricted", "content_visible": None},
                    "screenshot_captured": False,
                    "accessibility": None,
                }
            ],
            "coverage": {"complete": False},
            "timings": timings or [],
            "findings": [],
        },
    }
    if error is not None:
        row["error"] = error
    return row


def add_mandatory_evidence(artifacts: TempArtifacts) -> None:
    """Lighthouse (desktop + mobile) and security evidence: always mandatory."""
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})


def test_clean_public_only_does_not_require_controlled_shards(tmp_path):
    """A clean-public-only run must not require the ten legacy controlled shards."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_public([make_live_attempt(), make_live_attempt()])
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
    )

    # No controlled shard artifact exists, yet nothing is UNVERIFIED/FAIL.
    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"
    assert "controlled_scans" not in result.unverified
    assert result.passed is True
    assert result.full_acceptance is True
    # The clean public browser cohort is evaluated from its own artifact.
    assert result.metrics["clean_public_eligible_completion_rate"]["status"] == "PASS"
    assert result.metrics["clean_public_eligible_completion_rate"]["actual"] == 1.0
    assert result.metrics["clean_public_content_verified_rate"]["status"] == "PASS"
    assert result.metrics["clean_public_screenshot_coverage"]["status"] == "PASS"
    assert result.metrics["clean_public_accessibility_coverage"]["status"] == "PASS"
    assert result.metrics["clean_public_scanner_timeouts"]["status"] == "PASS"
    assert result.metrics["clean_public_public_p95_latency_ms"]["status"] == "PASS"


def test_clean_public_only_missing_artifact_fails(tmp_path):
    """A selected but missing clean-public artifact is a failure, not a pass."""
    artifacts = TempArtifacts(tmp_path)
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
    )

    assert result.metrics["clean_public_eligible_completion_rate"]["status"] == "UNVERIFIED"
    assert result.passed is False
    assert result.full_acceptance is False


def test_clean_public_only_malformed_artifact_fails(tmp_path):
    """Malformed clean-public evidence is UNVERIFIED."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_public([], malformed=True)
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
    )

    assert result.metrics["clean_public_content_verified_rate"]["status"] == "UNVERIFIED"
    assert result.full_acceptance is False


def test_clean_api_only_does_not_require_browser_artifacts(tmp_path):
    """A clean-API-only run must not require browser benchmark artifacts."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_api([make_api_attempt(), make_api_attempt()])
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_api=True,
    )

    assert result.metrics["controlled_scans"]["status"] == "DEFERRED"
    assert "controlled_scans" not in result.unverified
    # No browser cohort metrics were evaluated from API evidence.
    assert not any(name.startswith("clean_public_") for name in result.metrics)
    for browser_metric in (
        "content_verified_rate",
        "screenshot_coverage",
        "accessibility_coverage",
        "page_coverage_rate",
    ):
        # The legacy browser metric stays Clerk-deferred and unmeasured; the
        # API attempts never supplied a value for it.
        assert result.metrics[browser_metric]["status"] == "DEFERRED"
        assert result.metrics[browser_metric]["actual"] is None
        assert result.metrics[browser_metric]["evidence"] is False
    assert not any(name.startswith("clean_api_") and name.endswith((
        "content_verified_rate", "screenshot_coverage", "accessibility_coverage",
        "page_coverage_rate", "eligible_completion_rate",
    )) for name in result.metrics)
    assert result.passed is True
    assert result.full_acceptance is True
    assert result.metrics["clean_api_public_p95_latency_ms"]["status"] == "PASS"
    assert result.metrics["clean_api_container_p95_memory_mib"]["status"] == "PASS"
    assert result.metrics["clean_api_scanner_timeouts"]["status"] == "PASS"


def test_clean_api_only_missing_artifact_fails(tmp_path):
    """A selected but missing clean-api artifact is a failure."""
    artifacts = TempArtifacts(tmp_path)
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_api=True,
    )

    assert result.metrics["clean_api_public_p95_latency_ms"]["status"] == "UNVERIFIED"
    assert result.full_acceptance is False


def test_api_results_never_count_as_rendered_browser_pages(tmp_path):
    """API attempts must never satisfy rendered browser-page metrics.

    Even when clean_api is selected together with clean_public, the browser
    page evidence must come only from the clean-public artifact.  API attempts
    that lack rendering/screenshot/accessibility signals must not be counted
    as rendered pages, and must not dilute or satisfy browser thresholds.
    """
    artifacts = TempArtifacts(tmp_path)
    # A clean public cohort with a broken page: no content visible, no screenshot.
    artifacts.clean_public(
        [make_live_attempt(rendering={"content_visible": False}, screenshot=False)]
    )
    # API attempts look "complete" for transport but are not rendered pages.
    artifacts.clean_api([make_api_attempt() for _ in range(10)])
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
        clean_api=True,
    )

    # Browser page metrics were computed from clean-public only (the broken page).
    assert result.metrics["clean_public_content_verified_rate"]["actual"] == 0.0
    assert result.metrics["clean_public_content_verified_rate"]["status"] == "FAIL"
    assert result.metrics["clean_public_screenshot_coverage"]["actual"] == 0.0
    assert result.metrics["clean_public_screenshot_coverage"]["status"] == "FAIL"
    # API cohort has no browser page metrics at all.
    assert "clean_api_content_verified_rate" not in result.metrics
    assert "clean_api_screenshot_coverage" not in result.metrics
    # And the API attempts did not turn the browser failure into a pass.
    assert result.full_acceptance is False


def test_combined_clean_cohorts_are_evaluated_independently(tmp_path):
    """Combined clean-public + clean-API evaluate both cohorts independently."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_public([make_live_attempt()])
    # API cohort breaches the shared latency threshold (< 10000 ms).
    artifacts.clean_api([make_api_attempt(duration_ms=10_000)])
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
        clean_api=True,
    )

    # Clean public cohort passes...
    assert result.metrics["clean_public_public_p95_latency_ms"]["status"] == "PASS"
    assert result.metrics["clean_public_eligible_completion_rate"]["status"] == "PASS"
    # ...while the API cohort independently fails its own latency gate.
    assert result.metrics["clean_api_public_p95_latency_ms"]["actual"] == 10_000
    assert result.metrics["clean_api_public_p95_latency_ms"]["status"] == "FAIL"
    assert result.full_acceptance is False
    # The API failure did not corrupt the clean public cohort measurements.
    assert "clean_public_public_p95_latency_ms" in result.required_metrics
    assert "clean_api_public_p95_latency_ms" in result.required_metrics


def test_combined_clean_cohorts_require_both_artifacts(tmp_path):
    """Both selected clean cohorts are required; neither substitutes for the other."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_public([make_live_attempt()])
    # clean-api deliberately missing.
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
        clean_api=True,
    )

    assert result.metrics["clean_public_eligible_completion_rate"]["status"] == "PASS"
    assert result.metrics["clean_api_public_p95_latency_ms"]["status"] == "UNVERIFIED"
    assert result.full_acceptance is False

    # Reverse: only clean-api present.
    artifacts2 = TempArtifacts(tmp_path / "reverse")
    artifacts2.clean_api([make_api_attempt()])
    add_mandatory_evidence(artifacts2)
    result2 = evaluate(
        artifacts2.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
        clean_api=True,
    )
    assert result2.metrics["clean_public_eligible_completion_rate"]["status"] == "UNVERIFIED"
    assert result2.full_acceptance is False


def test_clean_public_requires_public_practice_only_when_enabled(tmp_path):
    """Public-practice artifacts are only required when public_benchmark is enabled."""
    # public_benchmark disabled: no public-practice artifacts needed.
    artifacts = TempArtifacts(tmp_path / "disabled")
    artifacts.clean_public([make_live_attempt()])
    add_mandatory_evidence(artifacts)
    result = evaluate(
        artifacts.root,
        commit_sha="abc123",
        public_benchmark_enabled=False,
        clean_public=True,
    )
    assert result.metrics["eligible_completion_rate"]["status"] == "DEFERRED"
    assert result.full_acceptance is True

    # public_benchmark enabled: missing public-practice shards are UNVERIFIED.
    artifacts2 = TempArtifacts(tmp_path / "enabled")
    artifacts2.clean_public([make_live_attempt()])
    add_mandatory_evidence(artifacts2)
    result2 = evaluate(
        artifacts2.root,
        commit_sha="abc123",
        public_benchmark_enabled=True,
        clean_public=True,
    )
    assert result2.metrics["eligible_completion_rate"]["status"] == "UNVERIFIED"
    assert result2.full_acceptance is False


def test_clean_runs_keep_lighthouse_and_security_mandatory(tmp_path):
    """Lighthouse and security evidence stay mandatory for clean-only runs."""
    # Missing Lighthouse desktop.
    artifacts = TempArtifacts(tmp_path / "no-lighthouse")
    artifacts.clean_public([make_live_attempt()])
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})
    result = evaluate(
        artifacts.root, commit_sha="abc123", public_benchmark_enabled=False, clean_public=True
    )
    assert result.metrics["lighthouse_desktop_performance"]["status"] == "UNVERIFIED"
    assert result.full_acceptance is False

    # Missing security SARIF.
    artifacts2 = TempArtifacts(tmp_path / "no-security")
    artifacts2.clean_api([make_api_attempt()])
    artifacts2.lighthouse_report("desktop", make_lighthouse_report())
    artifacts2.lighthouse_report("mobile", make_lighthouse_report())
    result2 = evaluate(
        artifacts2.root, commit_sha="abc123", public_benchmark_enabled=False, clean_api=True
    )
    assert result2.metrics["security_critical_high_findings"]["status"] == "UNVERIFIED"
    assert result2.full_acceptance is False


def test_clean_default_selection_still_requires_controlled_shards(tmp_path):
    """With no clean cohort selected the legacy controlled shards remain required."""
    artifacts = TempArtifacts(tmp_path)
    add_mandatory_evidence(artifacts)
    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=False)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"
    assert "controlled_scans" in result.unverified
    assert result.full_acceptance is False


def test_legacy_run_with_public_benchmark_keeps_thresholds_and_deferred(tmp_path):
    """The legacy full benchmark keeps its thresholds and DEFERRED semantics."""
    artifacts = TempArtifacts(tmp_path)
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)], revision="abc123")
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {"concurrency": 50, "p95_latency_ms": 2000, "memory_p95_bytes": 250})
    artifacts.lighthouse_report("desktop", make_lighthouse_report())
    artifacts.lighthouse_report("mobile", make_lighthouse_report())
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, commit_sha="abc123", public_benchmark_enabled=True)
    # All Clerk-cohort metrics stay DEFERRED, never PASS.
    for name in (
        "controlled_scans",
        "eligible_completion_rate",
        "content_verified_rate",
        "page_coverage_rate",
        "screenshot_coverage",
        "accessibility_coverage",
        "scanner_timeouts",
        "public_p95_latency_ms",
        "container_p95_memory_mib",
        "concurrency_p95_level50_ms",
    ):
        assert result.metrics[name]["status"] == "DEFERRED", name
    assert result.passed is True
    assert result.full_acceptance is True
    # No clean cohort metrics leak into a legacy run.
    assert not any(name.startswith(("clean_public_", "clean_api_")) for name in result.metrics)


def test_clean_public_browser_metrics_uncounted_pages_excluded(tmp_path):
    """Authentication-required pages are excluded from clean-public eligibility."""
    artifacts = TempArtifacts(tmp_path)
    artifacts.clean_public(
        [
            make_live_attempt(),
            make_live_attempt(
                status="authentication_required",
                rendering={"disposition": "authentication_required", "content_visible": False},
                screenshot=False,
                accessibility=None,
            ),
        ]
    )
    add_mandatory_evidence(artifacts)

    result = evaluate(
        artifacts.root, commit_sha="abc123", public_benchmark_enabled=False, clean_public=True
    )
    # 1 complete / 1 eligible (the auth-required attempt is excluded).
    assert result.metrics["clean_public_eligible_completion_rate"]["actual"] == 1.0
    assert result.metrics["clean_public_content_verified_rate"]["actual"] == 1.0