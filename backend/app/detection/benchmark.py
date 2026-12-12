"""Labelled benchmarking: true/false positives, precision, recall and F1.

A benchmark case pairs one :class:`DetectionInput` with the set of categories a
human labelled as genuinely present on that page. Findings are grouped by page
URL and category, then compared against the labels. The maths is intentionally
plain so the numbers in the report can be reproduced by hand.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .engine import DetectionEngine
from .models import BugCategory, DetectionInput, DetectionReport


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    input: DetectionInput
    expected: set[BugCategory] = Field(default_factory=set)


class CategoryScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0

    @property
    def precision(self) -> float:
        denom = self.true_positives + self.false_positives
        return self.true_positives / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.true_positives + self.false_negatives
        return self.true_positives / denom if denom else 0.0


class BenchmarkResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    duration_ms: int = 0
    per_category: list[CategoryScore] = Field(default_factory=list)
    report: DetectionReport | None = None

    def summary(self, *, include_timing: bool = False) -> dict[str, float | int]:
        """Scores are reproducible. Elapsed time is a separate run measurement."""
        metrics: dict[str, float | int] = {
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }
        if include_timing:
            metrics["duration_ms"] = self.duration_ms
        return metrics


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def score(engine: DetectionEngine, cases: list[BenchmarkCase]) -> BenchmarkResult:
    """Run ``engine`` over ``cases`` and compute detection quality metrics."""
    inputs = [case.input for case in cases]
    report = engine.run_all(inputs)

    detected: dict[str, set[BugCategory]] = {}
    for finding in report.findings:
        detected.setdefault(finding.url, set()).add(finding.category)

    tp = fp = fn = 0
    per_category: dict[BugCategory, CategoryScore] = {}

    def bucket(category: BugCategory) -> CategoryScore:
        return per_category.setdefault(
            category, CategoryScore(category=category.value)
        )

    for case in cases:
        url = case.input.page.url
        found = detected.get(url, set())
        truths = found & case.expected
        spurious = found - case.expected
        missed = case.expected - found

        tp += len(truths)
        fp += len(spurious)
        fn += len(missed)

        for category in truths:
            bucket(category).true_positives += 1
        for category in spurious:
            bucket(category).false_positives += 1
        for category in missed:
            bucket(category).false_negatives += 1

    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = _ratio(2 * precision * recall, precision + recall)

    return BenchmarkResult(
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        duration_ms=report.duration_ms,
        per_category=sorted(per_category.values(), key=lambda c: c.category),
        report=report,
    )
