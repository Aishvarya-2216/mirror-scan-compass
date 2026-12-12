"""Measured quality of the regression pipeline. Nothing here is fabricated.

Two things are scored:

* **Generation** — of the findings the detection engine produced, how many could
  be turned into a supported test, how many of those are structurally executable,
  and how many had to be marked unsupported.
* **Replay** — of the executable tests, how many *actually reproduce* the bug on
  the buggy fixture and how many *actually pass* on the corrected fixture. These
  numbers come from a real Chromium run and are only filled in when a caller
  supplies replay outcomes.

The maths is deliberately plain so every figure can be reproduced by hand from
the returned dataclasses.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from pydantic import BaseModel, ConfigDict, Field

from ..detection.models import BugCategory, BugFinding
from .actions import is_executable
from .generator import RegressionGenerator
from .models import (
    BenchmarkMetrics,
    GeneratedTest,
    ReplayOutcome,
    ReplayResult,
)


class RegressionCase(BaseModel):
    """One buggy/corrected fixture pair, described by URL path and device.

    The server serves the *same* path from the buggy or the corrected tree, so a
    test generated against the buggy build is replayed unchanged against the
    corrected build to prove it flips from failing to passing.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    #: path appended to the fixture origin, e.g. ``/`` or ``/mobile.html``
    path: str = "/"
    device: str = "desktop"
    #: crawler depth. A broken *internal link* is only classified as such when it
    #: is reached by following a link, so that case needs at least one hop.
    depth: int = 0
    #: categories a human confirmed are genuinely present on the buggy fixture
    expected: list[BugCategory] = Field(default_factory=list)
    #: categories whose tests are expected to reproduce the bug on the buggy build
    reproduce: list[BugCategory] = Field(default_factory=list)


def load_cases(path: str | Path) -> list[RegressionCase]:
    """Load the Phase 5 regression fixture cases from JSON."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [RegressionCase(**case) for case in raw["cases"]]


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def summarise(
    findings: list[BugFinding],
    replay: Sequence[tuple[GeneratedTest, ReplayResult, ReplayResult]] = (),
) -> BenchmarkMetrics:
    """Build the benchmark metrics from findings and optional replay outcomes.

    ``replay`` is a sequence of ``(test, buggy_result, corrected_result)`` triples
    captured from real runs. When it is empty the replay fields stay at zero,
    which is the honest value for a browser-free (generation-only) evaluation.
    """
    report = RegressionGenerator().generate_report(findings)
    tests = report.tests
    unsupported = [t for t in tests if not t.supported]
    generated = list(report.generated)
    executable = [t for t in tests if is_executable(t)]

    by_id = {t.test_id: t for t in tests}
    bugs_reproduced = 0
    corrected_passed = 0
    duration_ms = 0
    per_category_replay: dict[str, dict[str, int]] = {}
    for test, buggy, corrected in replay:
        if buggy.test_id not in by_id:
            continue
        duration_ms += max(0, buggy.duration_ms) + max(0, corrected.duration_ms)
        bucket = per_category_replay.setdefault(
            test.category.value,
            {"reproduced": 0, "corrected": 0},
        )
        if buggy.outcome is ReplayOutcome.failed:
            bugs_reproduced += 1
            bucket["reproduced"] += 1
        if corrected.outcome is ReplayOutcome.passed:
            corrected_passed += 1
            bucket["corrected"] += 1

    generated_counts: dict[str, int] = {}
    executable_counts: dict[str, int] = {}
    unsupported_counts: dict[str, int] = {}
    for test in generated:
        generated_counts[test.category.value] = (
            generated_counts.get(test.category.value, 0) + 1
        )
    for test in executable:
        executable_counts[test.category.value] = (
            executable_counts.get(test.category.value, 0) + 1
        )
    for test in unsupported:
        unsupported_counts[test.category.value] = (
            unsupported_counts.get(test.category.value, 0) + 1
        )

    categories = sorted(
        set(generated_counts)
        | set(executable_counts)
        | set(unsupported_counts)
        | set(per_category_replay)
    )
    per_category: dict[str, str] = {}
    for category in categories:
        replay_bucket = per_category_replay.get(category, {})
        parts = [
            f"generated={generated_counts.get(category, 0)}",
            f"executable={executable_counts.get(category, 0)}",
            f"unsupported={unsupported_counts.get(category, 0)}",
        ]
        if replay_bucket:
            parts.append(f"reproduced={replay_bucket.get('reproduced', 0)}")
            parts.append(f"corrected_pass={replay_bucket.get('corrected', 0)}")
        per_category[category] = ",".join(parts)

    denominator = len(executable)
    return BenchmarkMetrics(
        findings_total=len(findings),
        supported_findings=len(generated),
        unsupported_findings=len(unsupported),
        tests_generated=len(generated),
        executable_tests=len(executable),
        bugs_reproduced=bugs_reproduced,
        corrected_passed=corrected_passed,
        bug_reproduction_rate=round(_rate(bugs_reproduced, denominator), 4),
        corrected_pass_rate=round(_rate(corrected_passed, denominator), 4),
        execution_duration_ms=duration_ms,
        per_category=per_category,
    )
