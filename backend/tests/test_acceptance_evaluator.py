"""Tests for the production acceptance evaluator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from validation.acceptance_evaluator import (  # noqa: E402
    AcceptanceResult,
    THRESHOLDS,
    _compare,
    _p95,
    _rate,
    evaluate,
    format_report,
)


class TempArtifacts:
    """Helper to create a temporary artifacts directory structure."""

    def __init__(self, tmp_path: Path):
        self.root = tmp_path / "artifacts"
        self.root.mkdir(parents=True)

    def shard(self, index: int, attempts: list[dict]) -> Path:
        d = self.root / f"production-shard-{index}"
        d.mkdir(parents=True)
        data = {"revision": "abc123", "shard": index, "shards": 10, "attempts": attempts}
        (d / "result.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def practice(self, index: int, attempts: list[dict]) -> Path:
        d = self.root / f"public-practice-{index}"
        d.mkdir(parents=True)
        (d / "live.json").write_text(json.dumps(attempts), encoding="utf-8")
        return d

    def concurrency(self, level: int, data: dict) -> Path:
        d = self.root / f"concurrency-{level}"
        d.mkdir(parents=True)
        (d / f"concurrency-{level}.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def lighthouse_report(self, data: dict) -> Path:
        d = self.root / "lighthouse-report"
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    def sarif(self, data: dict) -> Path:
        d = self.root / "security"
        d.mkdir(parents=True)
        (d / "results.sarif").write_text(json.dumps(data), encoding="utf-8")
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
    findings: list[dict] | None = None,
) -> dict:
    return {
        "target": "https://example.com/",
        "status": status,
        "duration_ms": duration_ms,
        "api_status": 200,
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


def test_rate():
    assert _rate(0, 0) is None
    assert _rate(5, 10) == 0.5
    assert _rate(10, 10) == 1.0


def test_p95():
    assert _p95([]) is None
    assert _p95([100, 200, 300, 400, 500]) == 500
    assert _p95([1000]) == 1000


def test_compare():
    assert _compare(100, 100, "eq") is True
    assert _compare(99, 100, "eq") is False
    assert _compare(0.99, 0.99, "ge") is True
    assert _compare(0.98, 0.99, "ge") is False
    assert _compare(5000, 10000, "lt") is True
    assert _compare(10000, 10000, "lt") is False
    assert _compare(None, 100, "eq") is False


def test_all_pass(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # 10 shards × 15 attempts = 150 controlled scans, all successful
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])

    # 5 shards × public practice, all complete with confirmed findings
    confirmed_finding = {"verification": "confirmed", "category": "broken_link"}
    for i in range(5):
        attempts = [make_public_attempt(findings=[confirmed_finding]) for _ in range(16)]
        artifacts.practice(i, attempts)

    # Concurrency level 50, passing
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })

    # Lighthouse, all passing
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.96},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })

    # Security: zero findings
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, public_benchmark_enabled=True)

    # All non-deferred metrics should PASS
    for name in ("lighthouse_performance", "lighthouse_accessibility",
                 "lighthouse_best_practices", "lighthouse_seo",
                 "lighthouse_lcp_ms", "lighthouse_cls", "lighthouse_tbt_ms",
                 "security_critical_high_findings"):
        assert result.metrics[name]["status"] == "PASS", f"{name}: {result.metrics[name]['status']}"

    # All deferred metrics should PASS (clerk-deferred but evidence passes)
    for name in ("controlled_scans", "eligible_completion_rate",
                 "content_verified_rate", "page_coverage_rate",
                 "detector_precision", "detector_recall", "detector_f1",
                 "screenshot_coverage", "accessibility_coverage",
                 "scanner_timeouts", "public_p95_latency_ms",
                 "concurrency_p95_level50_ms", "container_p95_memory_mib"):
        assert result.metrics[name]["status"] == "PASS", f"{name}: {result.metrics[name]['status']}"

    assert result.passed is True
    assert result.full_acceptance is True
    assert len(result.failures) == 0
    assert len(result.unverified) == 0


def test_controlled_scans_fail(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # Only 140/150 successful
    for i in range(9):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])
    artifacts.shard(9, [make_controlled_attempt(False) for _ in range(5)]
                    + [make_controlled_attempt(True) for _ in range(10)])

    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])

    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.96},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "FAIL"
    assert result.passed is False


def test_missing_artifacts_unverified(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # No artifacts at all
    result = evaluate(artifacts.root, public_benchmark_enabled=True)

    # Everything should be UNVERIFIED or DEFERRED
    for name in result.metrics:
        status = result.metrics[name]["status"]
        assert status in ("UNVERIFIED", "DEFERRED"), f"{name}: {status}"

    assert len(result.unverified) > 0
    assert result.passed is False


def test_malformed_json_unverified(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # Write malformed JSON
    d = artifacts.root / "production-shard-0"
    d.mkdir(parents=True)
    (d / "result.json").write_text("{invalid json", encoding="utf-8")

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"


def test_missing_shard_unverified(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # Only 9 of 10 shards
    for i in range(9):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    assert result.metrics["controlled_scans"]["status"] == "UNVERIFIED"


def test_lighthouse_failing(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    # Lighthouse performance below 95
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.80},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    assert result.metrics["lighthouse_performance"]["status"] == "FAIL"
    assert result.passed is False


def test_security_findings_fail(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.96},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })
    # Security: 1 critical finding
    artifacts.sarif({
        "runs": [{"results": [{"level": "critical"}]}]
    })

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    assert result.metrics["security_critical_high_findings"]["status"] == "FAIL"
    assert result.passed is False


def test_clerk_deferred_evaluated_normally(tmp_path):
    """Clerk-dependent targets are excluded from eligibility, but metrics
    with complete evidence are still evaluated as PASS/FAIL, not DEFERRED."""
    artifacts = TempArtifacts(tmp_path)

    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])
    for i in range(5):
        confirmed_finding = {"verification": "confirmed", "category": "broken_link"}
        artifacts.practice(i, [make_public_attempt(findings=[confirmed_finding]) for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.96},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    for name in ("controlled_scans", "eligible_completion_rate",
                 "content_verified_rate", "page_coverage_rate",
                 "detector_precision", "detector_recall", "detector_f1",
                 "screenshot_coverage", "accessibility_coverage",
                 "scanner_timeouts", "public_p95_latency_ms",
                 "concurrency_p95_level50_ms", "container_p95_memory_mib"):
        assert result.metrics[name]["status"] == "PASS", f"{name}: {result.metrics[name]['status']}"


def test_no_public_benchmark_deferred(tmp_path):
    artifacts = TempArtifacts(tmp_path)

    # Even with perfect evidence, without public_benchmark, full acceptance
    # cannot be achieved.
    for i in range(10):
        artifacts.shard(i, [make_controlled_attempt(True) for _ in range(15)])
    for i in range(5):
        artifacts.practice(i, [make_public_attempt() for _ in range(16)])
    artifacts.concurrency(50, {
        "concurrency": 50,
        "p95_latency_ms": 2000,
        "memory_p95_bytes": 250 * 1024 * 1024,
    })
    artifacts.lighthouse_report({
        "categories": {
            "performance": {"score": 0.96},
            "accessibility": {"score": 0.97},
            "best-practices": {"score": 0.98},
            "seo": {"score": 0.99},
        },
        "audits": {
            "largest-contentful-paint": {"numericValue": 2000},
            "cumulative-layout-shift": {"numericValue": 0.05},
            "total-blocking-time": {"numericValue": 150},
        },
    })
    artifacts.sarif({"runs": [{"results": []}]})

    result = evaluate(artifacts.root, public_benchmark_enabled=False)
    # The evaluator itself doesn't block on public_benchmark; the workflow
    # does that. The evaluator just reports metrics.
    assert result.metrics["lighthouse_performance"]["status"] == "PASS"


def test_format_report_contains_table(tmp_path):
    artifacts = TempArtifacts(tmp_path)
    result = evaluate(artifacts.root, public_benchmark_enabled=True)
    report = format_report(result)
    assert "Metric | Actual | Required | Status" in report
    assert "ACCEPTANCE:" in report
