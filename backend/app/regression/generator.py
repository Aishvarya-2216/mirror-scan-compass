"""Turn detected bugs into structured, replayable regression tests.

The generator is the "Generator" component of the Phase 5 package. It is a pure
function of a :class:`BugFinding`: given the same finding it always produces the
same :class:`GeneratedTest`, including the same test id and the same Playwright
source. No browser is involved, no AI is consulted, and nothing is invented —
a finding whose evidence cannot support a reliable assertion is emitted with a
``unsupported`` generation status and the precise reason, never a guessed test.

Flow:

1. :func:`select_locator` (``locators.py``) picks the most stable locator the
   evidence supports,
2. :func:`build_template` (``templates.py``) produces the structured actions and
   assertions for the finding's category,
3. :func:`validate_test` (``actions.py``) proves the result is executable,
4. :func:`render_playwright_test` (``export.py``) renders the TypeScript.
"""

from __future__ import annotations

from time import perf_counter

from ..detection.models import BugFinding
from . import templates
from .actions import validate_test
from .export import render_playwright_test
from .models import (
    GeneratedTest,
    GenerationReport,
    GenerationStatus,
)


def test_id_for(finding: BugFinding) -> str:
    """Return the deterministic, unique id of the test that regresses ``finding``.

    The bug fingerprint is already unique per issue, so deriving the id from the
    category and the fingerprint means the id is stable across runs and can never
    collide between two different findings.
    """
    return f"regression-{finding.category.value}-{finding.fingerprint}"


def _description(finding: BugFinding) -> str:
    return (
        f"Regresses a {finding.severity.value}-severity "
        f"{finding.category.value} finding ({finding.verification.value}, "
        f"{finding.confidence.value} confidence) observed by the "
        f"{finding.persona} persona. The test fails while the bug is present and "
        f"passes once it is fixed."
    )


class RegressionGenerator:
    """Convert findings into :class:`GeneratedTest` objects."""

    def generate(self, finding: BugFinding) -> GeneratedTest:
        """Build the structured regression test for a single finding."""
        template = templates.build_template(finding)
        title = templates.TITLES.get(finding.category, finding.title)

        # A mobile finding declares the phone viewport it must run at, not the raw
        # measurement, so the exported spec can never pass just because the window
        # happened to be wide enough for the buggy content.
        viewport = (
            templates.mobile_viewport(finding)
            if finding.device == "mobile"
            else dict(finding.viewport)
        )

        test = GeneratedTest(
            test_id=test_id_for(finding),
            bug_fingerprint=finding.fingerprint,
            category=finding.category,
            severity=finding.severity,
            confidence=finding.confidence,
            verification=finding.verification,
            title=title,
            description=_description(finding),
            target_url=finding.url,
            preconditions=list(template.preconditions),
            viewport=viewport,
            device=finding.device,
            persona=finding.persona,
            notes=list(template.notes),
        )

        if not template.supported:
            # No template could be written without inventing behaviour: report
            # exactly why instead of guessing selectors or expectations.
            test.generation_status = GenerationStatus.unsupported
            test.unsupported_conditions = list(template.unsupported)
            test.playwright_source = render_playwright_test(test)
            return test

        test.locators = list(template.locators)
        test.actions = list(template.actions)
        test.assertions = list(template.assertions)

        # A structurally invalid test must never be presented as executable.
        problems = validate_test(test)
        if problems:
            test.generation_status = GenerationStatus.unsupported
            test.unsupported_conditions = [
                f"the generated test is not executable: {problem}"
                for problem in problems
            ]
            test.actions = []
            test.assertions = []
            test.locators = []
        test.playwright_source = render_playwright_test(test)
        return test

    def generate_report(
        self, findings: list[BugFinding], target_url: str = ""
    ) -> GenerationReport:
        """Generate tests for every finding and wrap them in a report."""
        started = perf_counter()
        tests = [self.generate(finding) for finding in findings]
        duration_ms = int((perf_counter() - started) * 1000)
        return GenerationReport(
            target_url=target_url,
            tests=tests,
            findings_total=len(findings),
            duration_ms=duration_ms,
        )


def generate(finding: BugFinding) -> GeneratedTest:
    """Module-level convenience wrapper around :class:`RegressionGenerator`."""
    return RegressionGenerator().generate(finding)


def generate_report(
    findings: list[BugFinding], target_url: str = ""
) -> GenerationReport:
    """Module-level convenience wrapper around :class:`RegressionGenerator`."""
    return RegressionGenerator().generate_report(findings, target_url)
