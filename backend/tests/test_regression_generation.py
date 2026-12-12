"""Browser-free tests for Phase 5 test generation.

Everything here is a pure function of a :class:`BugFinding`, so the whole file
runs without Chromium and is reproducible locally. It covers the parts of the
specification that do not need a real page: locator selection, unsupported
marking, escaping, action/assertion validation and export structure.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.detection.models import (
    BugCategory,
    BugFinding,
    Confidence,
    Evidence,
    Severity,
    VerificationStatus,
)
from app.regression import (
    ActionKind,
    AssertionKind,
    GenerationStatus,
    Locator,
    LocatorStrategy,
    RegressionAction,
    RegressionAssertion,
    RegressionGenerator,
    generate,
    is_executable,
    load_cases,
    select_locator,
    summarise,
    validate_test,
)
from app.regression.export import js_string, render_suite, safe_url

REGRESSION = Path(__file__).resolve().parents[1] / "fixture" / "regression"
PAGE_URL = "http://127.0.0.1:9/fixture/page.html"


def make(category: BugCategory, *, evidence=(), **overrides) -> BugFinding:
    """Build a minimal but complete finding for ``category``."""
    fields = dict(
        fingerprint="0123456789abcdef0123",
        title="Synthetic finding",
        description="Synthetic finding used by the regression unit tests.",
        category=category,
        severity=Severity.medium,
        confidence=Confidence.high,
        verification=VerificationStatus.confirmed,
        url=PAGE_URL,
        persona="crawler",
        device="desktop",
        viewport={"width": 1440, "height": 900},
    )
    fields.update(overrides)
    return BugFinding(evidence=list(evidence), **fields)


def dom(**data) -> Evidence:
    return Evidence(kind="dom", summary="dom evidence", data=data)


def console(message: str) -> Evidence:
    return Evidence(kind="console", summary="console evidence", data={"message": message})


# --------------------------------------------------------------------------- #
# Locator selection
# --------------------------------------------------------------------------- #


def test_locator_prefers_a_stable_test_id():
    choice = select_locator(
        make(BugCategory.obstructed_control, evidence=[dom(test_id="save", id="saveBtn", role="button", accessible_name="Save")])
    )
    assert choice.locator is not None
    assert choice.locator.strategy is LocatorStrategy.test_id
    assert choice.locator.value == "save"


def test_locator_prefers_role_and_name_over_label_and_id():
    choice = select_locator(
        make(BugCategory.obstructed_control, evidence=[dom(role="button", accessible_name="Save", label="Save form", id="saveBtn")])
    )
    assert choice.locator is not None
    assert choice.locator.strategy is LocatorStrategy.role_name
    assert (choice.locator.value, choice.locator.name) == ("button", "Save")


def test_locator_prefers_a_label_over_an_element_id():
    choice = select_locator(
        make(BugCategory.missing_accessible_name, evidence=[dom(label="Email", id="contact")])
    )
    assert choice.locator is not None
    assert choice.locator.strategy is LocatorStrategy.label
    assert choice.locator.value == "Email"


def test_locator_uses_an_element_id_before_a_css_token():
    choice = select_locator(
        make(BugCategory.keyboard_navigation, evidence=[dom(id="kb", locator="div[type=button]")])
    )
    assert choice.locator is not None
    assert choice.locator.strategy is LocatorStrategy.element_id
    assert choice.locator.value == "kb"


def test_locator_falls_back_to_a_recorded_type_token():
    choice = select_locator(
        make(BugCategory.keyboard_navigation, evidence=[dom(locator="input[type=email]")])
    )
    assert choice.locator is not None
    assert choice.locator.strategy is LocatorStrategy.css
    assert choice.locator.value == 'input[type="email"]'


def test_positional_tokens_are_rejected_as_fragile():
    choice = select_locator(
        make(BugCategory.obstructed_control, evidence=[dom(target="button:3")])
    )
    assert choice.locator is None
    assert any("positional" in reason for reason in choice.reasons)


def test_missing_element_information_is_never_invented():
    choice = select_locator(make(BugCategory.missing_accessible_name))
    assert choice.locator is None
    assert any("no test id" in reason for reason in choice.reasons)


def test_locator_rank_order_is_the_specified_priority():
    assert [
        LocatorStrategy.test_id,
        LocatorStrategy.role_name,
        LocatorStrategy.label,
        LocatorStrategy.element_id,
        LocatorStrategy.css,
    ] == sorted(LocatorStrategy, key=lambda strategy: Locator(strategy=strategy, value="x").rank)


# --------------------------------------------------------------------------- #
# Generation
# --------------------------------------------------------------------------- #


def test_generation_is_deterministic():
    finding = make(
        BugCategory.javascript_exception, evidence=[console("Error: boom")]
    )
    first, second = generate(finding), generate(finding)
    assert first.test_id == second.test_id
    assert first.playwright_source == second.playwright_source
    assert first.model_dump() == second.model_dump()


def test_test_id_embeds_category_and_fingerprint_and_is_unique_per_category():
    broken = generate(make(BugCategory.broken_link))
    other = generate(make(BugCategory.http_error))
    assert broken.test_id == f"regression-broken_link-{broken.bug_fingerprint}"
    assert broken.test_id != other.test_id


@pytest.mark.parametrize(
    "category, evidence",
    [
        (BugCategory.broken_link, [Evidence(kind="network", summary="s", data={"url": PAGE_URL, "status_code": 404})]),
        (BugCategory.http_error, [Evidence(kind="network", summary="s", data={"url": PAGE_URL + "/asset.js", "status_code": 404})]),
        (BugCategory.network_failure, [Evidence(kind="network", summary="s", data={"url": PAGE_URL + "/asset.js", "error": "net::ERR_FAILED"})]),
        (BugCategory.javascript_exception, [console("Error: boom")]),
        (BugCategory.obstructed_control, [dom(test_id="save")]),
        (BugCategory.missing_accessible_name, [dom(test_id="icon-only")]),
        (BugCategory.keyboard_navigation, [dom(test_id="kb")]),
        (BugCategory.mobile_overflow, []),
        (BugCategory.form_validation, [dom(field="code", required=True, value_kind="empty")]),
        (BugCategory.repeated_interaction, [Evidence(kind="network", summary="s", data={"target": "contact", "error": "duplicate"})]),
    ],
)
def test_every_supported_category_produces_an_executable_test(category, evidence):
    test = generate(make(category, evidence=evidence))
    assert test.generation_status is GenerationStatus.generated
    assert test.unsupported_conditions == []
    assert is_executable(test)
    assert test.actions and test.assertions
    assert test.playwright_source.strip()


@pytest.mark.parametrize(
    "category",
    [
        BugCategory.interrupted_journey,
        BugCategory.stuck_loading,
        BugCategory.slow_loading,
        BugCategory.invisible_focus,
        BugCategory.overlapping_elements,
    ],
)
def test_categories_without_a_reliable_assertion_are_marked_unsupported(category):
    test = generate(make(category))
    assert test.generation_status is GenerationStatus.unsupported
    assert test.unsupported_conditions
    assert not test.actions and not test.assertions and not test.locators
    assert not is_executable(test)


def test_javascript_finding_without_a_message_is_unsupported():
    test = generate(
        make(
            BugCategory.javascript_exception,
            evidence=[Evidence(kind="console", summary="s", data={"message": ""})],
            actual=None,
        )
    )
    assert test.generation_status is GenerationStatus.unsupported
    assert "no exception message" in test.unsupported_conditions[0]


def test_form_rule_other_than_required_empty_is_unsupported():
    test = generate(
        make(
            BugCategory.form_validation,
            evidence=[dom(field="code", required=False, value_kind="filled")],
        )
    )
    assert test.generation_status is GenerationStatus.unsupported
    assert "required field accepts an empty value" in test.unsupported_conditions[0]


def test_unsupported_source_explains_itself_instead_of_inventing_a_test():
    test = generate(make(BugCategory.interrupted_journey))
    assert "could not be turned into a regression test" in test.playwright_source
    assert test.unsupported_conditions[0] in test.playwright_source


def test_reported_source_never_runs_without_an_assertion():
    test = generate(make(BugCategory.obstructed_control, evidence=[dom(test_id="save")]))
    assert "expect(" in test.playwright_source
    assert "import { test, expect } from '@playwright/test';" in test.playwright_source


def test_generation_report_counts_supported_and_unsupported():
    findings = [
        make(BugCategory.broken_link, evidence=[Evidence(kind="network", summary="s", data={"url": PAGE_URL, "status_code": 404})]),
        make(BugCategory.interrupted_journey),
    ]
    report = RegressionGenerator().generate_report(findings, "http://example.test")
    assert report.findings_total == 2
    assert len(report.generated) == 1
    assert len(report.unsupported) == 1
    assert report.categories() == {"broken_link": 1, "interrupted_journey": 1}


# --------------------------------------------------------------------------- #
# Escaping and URL hygiene
# --------------------------------------------------------------------------- #


def test_untrusted_strings_are_escaped_into_a_single_literal():
    nasty = 'He said "hi"\n`tick` ' + chr(92) + "</script>"
    source = generate(make(BugCategory.javascript_exception, evidence=[console(nasty)])).playwright_source
    literal = js_string(nasty)
    assert literal in source
    # The raw text can never appear verbatim, so it cannot break out of the string.
    assert "\n" not in literal
    assert nasty not in source
    assert json.loads(literal) == nasty


def test_exported_urls_never_carry_credentials_or_tokens():
    assert safe_url("http://user:secret@127.0.0.1:8080/page?token=abc") == (
        "http://127.0.0.1:8080/page?token=abc"
    )
    finding = make(
        BugCategory.broken_link,
        url="http://user:secret@127.0.0.1:9/page.html",
        evidence=[Evidence(kind="network", summary="s", data={"url": "http://user:secret@127.0.0.1:9/page.html", "status_code": 404})],
    )
    assert "secret" not in generate(finding).playwright_source


def test_exported_url_with_a_single_host_keeps_the_port():
    assert safe_url("http://127.0.0.1:8080/x") == "http://127.0.0.1:8080/x"


def test_suite_export_contains_imports_and_a_describe_block():
    tests = [generate(make(BugCategory.javascript_exception, evidence=[console("Error: boom")]))]
    suite = render_suite(tests)
    assert "@playwright/test" in suite
    assert "test.describe(" in suite
    assert "npx playwright test" in suite


def test_exported_typescript_is_structurally_valid():
    """Every rendered file must be valid TypeScript.

    ``import`` may only appear at the top level, so a suite emits it exactly once
    before any test; and ``test.use`` is ``describe``-scoped in Playwright, so it
    is emitted inside a per-test ``test.describe`` and never shared between
    tests of different viewports.
    """
    tests = [
        generate(
            make(BugCategory.javascript_exception, evidence=[console("Error: boom")])
        ),
        generate(make(BugCategory.mobile_overflow)),
    ]
    for source in (render_suite(tests), tests[0].playwright_source):
        lines = source.splitlines()
        # Exactly one import, at column 0, before any test is declared.
        assert [line for line in lines if line.startswith("import")] == [
            "import { test, expect } from '@playwright/test';"
        ]
        assert not any(
            line.startswith(" ") and line.strip().startswith("import")
            for line in lines
        )
        assert lines.index("import { test, expect } from '@playwright/test';") < next(
            i for i, line in enumerate(lines) if line.strip().startswith("test")
        )

    suite = render_suite(tests)
    assert suite.count("test.describe(") == len(tests)
    uses = [line for line in suite.splitlines() if "test.use(" in line]
    assert uses and all(line.startswith("  ") for line in uses)


# --------------------------------------------------------------------------- #
# Action and assertion validation
# --------------------------------------------------------------------------- #


def test_actions_without_their_required_payload_are_rejected():
    test = generate(make(BugCategory.javascript_exception, evidence=[console("Error: boom")]))
    assert validate_test(test) == []

    broken = test.model_copy(deep=True)
    broken.actions = [RegressionAction(kind=ActionKind.click)]
    assert validate_test(broken) == ["click action has no locator"]
    assert not is_executable(broken)


def test_assertion_requiring_a_resource_url_must_record_it():
    assertion = RegressionAssertion(kind=AssertionKind.no_failed_requests)
    test = generate(make(BugCategory.javascript_exception, evidence=[console("Error: boom")]))
    test.assertions = [assertion]
    assert validate_test(test) == ["no_failed_requests assertion has no resource url"]


def test_a_test_with_no_actions_is_not_executable():
    test = generate(make(BugCategory.javascript_exception, evidence=[console("Error: boom")]))
    test.actions = []
    assert "test has no actions" in validate_test(test)
    assert not is_executable(test)


def test_unsupported_tests_are_never_executable():
    test = generate(make(BugCategory.interrupted_journey))
    assert validate_test(test) == []
    assert not is_executable(test)


# --------------------------------------------------------------------------- #
# Benchmark metrics without a browser
# --------------------------------------------------------------------------- #


def test_benchmark_reports_honest_zeroes_when_no_replay_ran():
    metrics = summarise(
        [
            make(BugCategory.broken_link, evidence=[Evidence(kind="network", summary="s", data={"url": PAGE_URL, "status_code": 404})]),
            make(BugCategory.interrupted_journey),
        ]
    )
    assert metrics.findings_total == 2
    assert metrics.tests_generated == 1
    assert metrics.executable_tests == 1
    assert metrics.unsupported_findings == 1
    # No replay outcome was supplied, so reproduction cannot be claimed.
    assert metrics.bugs_reproduced == 0
    assert metrics.bug_reproduction_rate == 0.0
    assert metrics.corrected_pass_rate == 0.0
    assert metrics.execution_duration_ms == 0


def test_regression_cases_file_matches_the_model():
    cases = load_cases(REGRESSION / "cases.json")
    names = [case.name for case in cases]
    assert names == [
        "broken-link",
        "http-response-failure",
        "javascript-exception",
        "obstructed-control",
        "missing-accessible-name",
        "keyboard-navigation",
        "form-validation",
        "mobile-overflow",
    ]
    for case in cases:
        assert case.path.startswith("/")
        assert case.expected, case.name
        assert set(case.reproduce) <= set(case.expected), case.name
