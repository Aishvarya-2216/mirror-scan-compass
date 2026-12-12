"""Benchmark the detection engine against labelled fixture observations.

The fixtures under ``fixture/benchmark/cases.json`` are browser observations
captured from the reviewed loopback websites, annotated with the bug categories
a human confirmed were genuinely present. Running the engine over them and
comparing the detected set with the labels yields the usual detection metrics:
true/false positives, false negatives, precision, recall and F1.

Because the engine is pure (no I/O), this whole benchmark runs without a
browser and its numbers are reproducible locally.
"""

import json
from pathlib import Path

from app.detection import BugCategory, DetectionEngine
from app.detection.benchmark import BenchmarkCase, score
from app.detection.models import VerificationStatus

CASES_PATH = (
    Path(__file__).resolve().parents[1] / "fixture" / "benchmark" / "cases.json"
)


def load_cases() -> list[BenchmarkCase]:
    raw = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    return [BenchmarkCase(**case) for case in raw["cases"]]


def benchmark():
    return score(DetectionEngine(), load_cases())


# --------------------------------------------------------------------------- #
# Labelled quality
# --------------------------------------------------------------------------- #


def test_benchmark_metrics_against_labelled_fixtures():
    result = benchmark()
    # Every genuinely present category on the clean/defect fixtures is found and
    # nothing extra is invented, except for the documented out-of-scope case.
    assert result.true_positives == 15
    assert result.false_positives == 0
    assert result.false_negatives == 1
    assert result.precision == 1.0
    assert round(result.recall, 4) == 0.9375
    assert round(result.f1, 4) == 0.9677
    assert result.duration_ms >= 0


def test_only_off_origin_link_is_missed():
    # The single false negative is the external dead link MIRROR is not
    # permitted to follow; every other labelled case is fully detected.
    engine = DetectionEngine()
    missed_cases = []
    for case in load_cases():
        found = {
            finding.category
            for finding in engine.run(case.input).findings
        }
        if case.expected - found:
            missed_cases.append(case.name)
    assert missed_cases == ["external_broken_link_requires_human_verification"]


def test_clean_fixture_produces_no_false_positive():
    for case in load_cases():
        if case.expected:
            continue
        result = score(DetectionEngine(), [case])
        assert result.false_positives == 0
        assert result.true_positives == 0


# --------------------------------------------------------------------------- #
# Structure of the benchmark itself
# --------------------------------------------------------------------------- #


def test_every_category_is_owned_by_a_detector():
    engine = DetectionEngine()
    owned = {category for detector in engine.detectors for category in detector.categories}
    assert owned == set(BugCategory)


def test_reported_findings_never_confirm_a_low_confidence_guess():
    result = benchmark()
    findings = result.report.findings if result.report else []
    assert findings
    for finding in findings:
        if finding.verification is VerificationStatus.confirmed:
            assert finding.confidence.value in {"medium", "high"}


def test_benchmark_is_deterministic():
    first = benchmark()
    second = benchmark()
    assert first.summary() == second.summary()
    assert [f.fingerprint for f in first.report.findings] == [
        f.fingerprint for f in second.report.findings
    ]
