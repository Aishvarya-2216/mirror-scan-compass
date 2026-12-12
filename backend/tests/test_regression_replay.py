"""Replay a generated regression test against the buggy and corrected fixtures.

This is the Phase 5 evidence that the generated tests are genuine: a test that
crawls the *buggy* fixture and is then replayed against the *corrected* fixture
served from the same origin must fail on the buggy build and pass on the fixed
build. Nothing here is asserted from a canned fixture — every verdict comes from
a real Chromium run through the controlled replay executor.

Chromium is required, so these tests run on GitHub Actions; the Windows
development sandbox cannot spawn a browser. They are not skipped or weakened to
pass — a missing browser is a genuine failure, exactly as for the rest of the
browser-backed suite.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.crawler import crawl
from app.detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    Severity,
    VerificationStatus,
)
from app.network import Budget
from app.policy import Policy, parse_url
from app.regression import (
    ActionKind,
    AssertionKind,
    GeneratedTest,
    GenerationStatus,
    Locator,
    LocatorStrategy,
    RegressionAction,
    RegressionAssertion,
    ReplayExecutor,
    ReplayOutcome,
    ReplayResult,
    ReplayStatus,
    generate,
    load_cases,
    summarise,
)
from app.regression.export import render_suite
from app.scanner import browser_session, open_page

pytestmark = pytest.mark.anyio

REGRESSION = Path(__file__).resolve().parents[1] / "fixture" / "regression"
CASES = load_cases(REGRESSION / "cases.json")
CASE_BY_NAME = {case.name: case for case in CASES}

#: CI sets this to a file path so the measured benchmark can be published.
BENCHMARK_OUT = os.environ.get("MIRROR_BENCHMARK_OUT", "")

#: A deliberately missing placeholder that no fixture serves.
_ABSENT = "#mirror-there-is-no-such-control"


async def approve(site, path: str):
    """Approve the fixture origin for one URL path (the port is already trusted)."""
    return await Policy.from_env().approve(parse_url(site.origin + path))


async def findings_for(target, case) -> list[BugFinding]:
    """Crawl the buggy tree and keep only the categories the case declares."""
    result = await crawl(
        target,
        max_depth=case.depth,
        max_pages=10,
        mobile=case.device == "mobile",
    )
    return [bug for bug in result.bugs if bug.category in case.expected]


async def reproduce(site, case) -> tuple[list[BugFinding], list[tuple]]:
    """Crawl the buggy tree, then replay each generated test on both trees.

    Returns the findings and one ``(test, buggy_result, corrected_result)`` triple
    per replayed test. The document root is swapped between the two trees *behind
    the same origin*, so the generated test is replayed completely unchanged.
    """
    target = await approve(site, case.path)
    findings = await findings_for(target, case)
    tests = [generate(finding) for finding in findings]
    triples: list[tuple[GeneratedTest, ReplayResult, ReplayResult]] = []

    async with ReplayExecutor(target) as executor:
        for test in tests:
            buggy = await executor.run(test)
            assert buggy.outcome is ReplayOutcome.failed, (
                f"{case.name}: {test.test_id} did not reproduce the bug on the "
                f"buggy fixture: {buggy.outcome.value} ({buggy.message})"
            )
            assert test.replay_status is ReplayStatus.failed
            assert test.execution_duration_ms is not None
            assert test.failure_evidence, "a failed replay must capture evidence"

            site.root = REGRESSION / "corrected"
            corrected = await executor.run(test)
            assert corrected.outcome is ReplayOutcome.passed, (
                f"{case.name}: {test.test_id} did not pass on the corrected "
                f"fixture: {corrected.outcome.value} ({corrected.message})"
            )
            assert test.replay_status is ReplayStatus.passed

            site.root = REGRESSION / "buggy"
            triples.append((test, buggy, corrected))
    return findings, triples


# --------------------------------------------------------------------------- #
# §4 — a valid regression test fails on the buggy build and passes when fixed
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
async def test_generated_test_fails_on_buggy_and_passes_on_corrected(
    regression_site, case
):
    findings, triples = await reproduce(regression_site, case)
    assert findings, (
        f"{case.name}: the buggy fixture produced no "
        f"{[category.value for category in case.expected]} finding"
    )
    for test, _, _ in triples:
        assert test.generation_status is GenerationStatus.generated
        assert test.unsupported_conditions == []
    reproduced = {
        test.category.value
        for test, buggy, _ in triples
        if buggy.outcome is ReplayOutcome.failed
    }
    assert reproduced == {category.value for category in case.reproduce}


async def test_replay_records_real_execution_evidence(regression_site):
    target = await approve(regression_site, "/js-error.html")
    findings = await findings_for(target, CASE_BY_NAME["javascript-exception"])
    test = generate(findings[0])

    async with ReplayExecutor(target) as executor:
        result = await executor.run(test)

    assert result.outcome is ReplayOutcome.failed
    assert result.duration_ms > 0
    assert result.assertions_run >= 1
    assert result.assertions_passed == 0
    assert result.console_errors, "the uncaught exception must be captured"
    assert any(line.startswith("FAIL:") for line in result.evidence)


# --------------------------------------------------------------------------- #
# §4 — outcomes: unsupported, inconclusive, and never arbitrary code
# --------------------------------------------------------------------------- #


def manual_test(*, actions, assertions, url: str) -> GeneratedTest:
    """Build a well-formed structured test by hand (never rendered to disk)."""
    return GeneratedTest(
        test_id="regression-manual-0000000000000000",
        bug_fingerprint="00000000000000000000",
        category=BugCategory.javascript_exception,
        severity=Severity.high,
        confidence=Confidence.high,
        verification=VerificationStatus.confirmed,
        title="Manual structured test",
        description="A structured test built directly from the closed enums.",
        target_url=url,
        viewport={"width": 1440, "height": 900},
        device="desktop",
        persona="crawler",
        actions=actions,
        assertions=assertions,
    )


async def test_replay_reports_unsupported_test_as_unsupported(regression_site):
    target = await approve(regression_site, "/index.html")
    unsupported = generate(
        BugFinding(
            fingerprint="0123456789abcdef0123",
            title="Journey interrupted",
            description="A journey finding without a replayable action log.",
            category=BugCategory.interrupted_journey,
            severity=Severity.medium,
            confidence=Confidence.high,
            verification=VerificationStatus.confirmed,
            url=str(target.url),
            persona="normal",
            device="desktop",
            viewport={"width": 1440, "height": 900},
        )
    )
    assert unsupported.generation_status is GenerationStatus.unsupported

    async with ReplayExecutor(target) as executor:
        result = await executor.run(unsupported)

    assert result.outcome is ReplayOutcome.unsupported
    assert result.duration_ms >= 0
    # A test that was never rendered may never touch the page.
    assert result.evidence == []


async def test_replay_is_inconclusive_when_a_recorded_action_times_out(
    regression_site,
):
    target = await approve(regression_site, "/index.html")
    test = manual_test(
        actions=[
            RegressionAction(kind=ActionKind.goto, url=str(target.url)),
            RegressionAction(
                kind=ActionKind.wait_for,
                locator=Locator(strategy=LocatorStrategy.css, value=_ABSENT),
                state="visible",
                timeout_ms=300,
            ),
        ],
        assertions=[
            RegressionAssertion(kind=AssertionKind.response_ok, match=str(target.url))
        ],
        url=str(target.url),
    )
    async with ReplayExecutor(target) as executor:
        result = await executor.run(test)

    # A recorded action that cannot be performed is the environment's fault, not
    # proof the bug is fixed, so the verdict is inconclusive rather than failed.
    assert result.outcome is ReplayOutcome.inconclusive
    assert "could not be performed" in result.message
    assert test.replay_status is ReplayStatus.inconclusive
    assert test.failure_evidence == []


# --------------------------------------------------------------------------- #
# §8/§9 — browser cleanup and per-test isolation
# --------------------------------------------------------------------------- #


async def test_replay_executor_closes_its_browser(regression_site):
    target = await approve(regression_site, "/index.html")
    executor = ReplayExecutor(target)
    await executor.__aenter__()
    browser = executor.browser
    assert browser is not None and browser.is_connected()
    await executor.__aexit__(None, None, None)
    assert executor.browser is None
    assert not browser.is_connected(), "the shared browser must be closed on exit"


async def test_each_replay_runs_in_a_fresh_context(regression_site):
    target = await approve(regression_site, "/index.html")
    async with browser_session(target) as browser:
        async with open_page(browser, target, Budget()) as (page, _network):
            await page.goto(str(target.url), wait_until="load")
            await page.evaluate("() => localStorage.setItem('mirror', 'first')")
        async with open_page(browser, target, Budget()) as (page, _network):
            await page.goto(str(target.url), wait_until="load")
            leaked = await page.evaluate(
                "() => localStorage.getItem('mirror') || ''"
            )
    # Cookies and storage never leak between the isolated contexts of two runs.
    assert leaked == ""


# --------------------------------------------------------------------------- #
# §7 — verify the exported TypeScript with Playwright's own test runner
# --------------------------------------------------------------------------- #

#: CI points this at a directory where ``@playwright/test`` is installed.
TS_RUNNER = os.environ.get("MIRROR_TS_RUNNER_DIR", "")


def _playwright_runner(runner: Path, spec: Path) -> subprocess.CompletedProcess:
    """Run one exported spec file with Playwright's TypeScript test runner."""
    return subprocess.run(
        [
            "npx",
            "playwright",
            "test",
            spec.name,
            "--reporter=line",
            "--workers=1",
            "--retries=0",
        ],
        cwd=str(runner),
        capture_output=True,
        text=True,
        timeout=600,
    )


@pytest.mark.skipif(
    not TS_RUNNER,
    reason="Playwright's TypeScript runner is not installed here; set "
    "MIRROR_TS_RUNNER_DIR to a directory that contains @playwright/test.",
)
async def test_exported_typescript_fails_on_buggy_and_passes_on_corrected(
    regression_site,
):
    """The generated ``.spec.ts`` must behave exactly as the replay reports.

    The structured replay uses MIRROR's own interpreter; this test proves the
    *exported TypeScript* behaves the same way when Playwright runs it: failing
    against the buggy fixture and passing against the corrected one. It only runs
    where Node and ``@playwright/test`` are available, which CI provides.
    """
    assert shutil.which("npx"), "MIRROR_TS_RUNNER_DIR is set but npx is not on PATH"
    runner = Path(TS_RUNNER)

    findings: list[BugFinding] = []
    for case in CASES:
        target = await approve(regression_site, case.path)
        findings += await findings_for(target, case)
    tests = [generate(finding) for finding in findings]
    assert any(test.supported for test in tests), (
        "the buggy fixture must yield at least one supported test"
    )

    spec = runner / "mirror-regression.spec.ts"
    spec.write_text(render_suite(tests), encoding="utf-8")

    buggy = _playwright_runner(runner, spec)
    assert buggy.returncode != 0, (
        "the exported tests must fail against the buggy fixture\n"
        f"{buggy.stdout}\n{buggy.stderr}"
    )

    regression_site.root = REGRESSION / "corrected"
    try:
        corrected = _playwright_runner(runner, spec)
    finally:
        regression_site.root = REGRESSION / "buggy"
    assert corrected.returncode == 0, (
        "the exported tests must pass against the corrected fixture\n"
        f"{corrected.stdout}\n{corrected.stderr}"
    )


# --------------------------------------------------------------------------- #
# §7 — the benchmark over the whole fixture set, measured from real runs
# --------------------------------------------------------------------------- #


async def test_benchmark_measures_real_reproduction(regression_site):
    """Score the pipeline from genuine crawls and replays of every fixture pair.

    Every number comes from a real Chromium run. Nothing is hard-coded, so the
    benchmark cannot pass unless the generated tests really do reproduce each
    bug on the buggy tree and really do pass on the corrected tree.
    """
    findings: list[BugFinding] = []
    triples: list[tuple[GeneratedTest, ReplayResult, ReplayResult]] = []
    for case in CASES:
        case_findings, case_triples = await reproduce(regression_site, case)
        findings += case_findings
        triples += case_triples

    metrics = summarise(findings, triples)

    assert metrics.findings_total == len(findings) >= len(CASES)
    assert metrics.unsupported_findings == 0
    assert metrics.tests_generated == metrics.supported_findings == len(triples)
    assert metrics.executable_tests == metrics.tests_generated
    # Every executable test reproduced the bug on the buggy fixture ...
    assert metrics.bugs_reproduced == metrics.executable_tests
    # ... and passed on the corrected fixture.
    assert metrics.corrected_passed == metrics.executable_tests
    assert metrics.bug_reproduction_rate == 1.0
    assert metrics.corrected_pass_rate == 1.0
    assert metrics.execution_duration_ms > 0

    if BENCHMARK_OUT:
        Path(BENCHMARK_OUT).write_text(
            metrics.model_dump_json(indent=2), encoding="utf-8"
        )
