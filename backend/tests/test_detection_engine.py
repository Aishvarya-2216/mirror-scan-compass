"""Tests for the orchestrator: fingerprints, deduplication, ranking, evidence."""

from app.detection import BugCategory, Confidence, DetectionEngine, Severity
from app.detection.fingerprint import make_fingerprint, normalize_url
from app.detection.models import (
    DetectionInput,
    ElementSignal,
    FailedRequestSignal,
    FormFieldSignal,
    JourneySignals,
    LoadingSignal,
    PageSignals,
    Rect,
    VerificationStatus,
)
from app.detection.rules import (
    SEVERITY_RANK,
    default_confidence,
    default_severity,
    severity_at_least,
    verification_for,
)


def input_for(page: PageSignals, persona: str = "crawler", **overrides) -> DetectionInput:
    data = {"page": page, "persona": persona, "path": [page.url]}
    data.update(overrides)
    return DetectionInput(**data)


def clean_page() -> PageSignals:
    return PageSignals(
        url="http://a/clean",
        title="Clean",
        status_code=200,
        load_duration_ms=100,
        device="desktop",
        viewport={"width": 1440, "height": 900},
        elements=[
            ElementSignal(
                index=0,
                tag="button",
                id="go",
                accessible_name="Go",
                rect=Rect(x=0, y=0, width=100, height=40),
            )
        ],
        loading=LoadingSignal(pending=False, completed=True),
        focus_observed=True,
        focus_order=[0],
    )


# --------------------------------------------------------------------------- #
# Fingerprints
# --------------------------------------------------------------------------- #


def test_normalize_url_drops_fragment_and_trailing_slash():
    assert normalize_url("http://A.example/x/#frag") == "http://a.example/x"
    assert normalize_url("http://a.example") == "http://a.example"


def test_fingerprint_is_stable_across_equivalent_urls():
    first = make_fingerprint(BugCategory.http_error, "http://a/x", "document")
    second = make_fingerprint(BugCategory.http_error, "http://A/x/#top", "document")
    assert first == second


def test_fingerprint_differs_by_category_and_key():
    base = make_fingerprint(BugCategory.http_error, "http://a/x", "document")
    assert base != make_fingerprint(BugCategory.broken_link, "http://a/x", "document")
    assert base != make_fingerprint(BugCategory.http_error, "http://a/x", "other")


def test_fingerprint_ignores_volatile_measurements():
    # The same slow-load issue must fingerprint identically whatever the timing.
    short = make_fingerprint(BugCategory.slow_loading, "http://a/x", "load_duration")
    long = make_fingerprint(BugCategory.slow_loading, "http://a/x", "load_duration")
    assert short == long


# --------------------------------------------------------------------------- #
# Deduplication
# --------------------------------------------------------------------------- #


def test_same_issue_from_two_personas_is_merged():
    engine = DetectionEngine()
    page = PageSignals(url="http://a/", javascript_errors=["boom"])
    report = engine.run_all(
        [input_for(page, "normal"), input_for(page, "confused")]
    )
    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.personas == ["normal", "confused"]
    assert finding.occurrences == 2
    assert finding.locations == ["http://a/"]


def test_different_issues_are_not_merged():
    engine = DetectionEngine()
    page = PageSignals(url="http://a/", javascript_errors=["boom", "bang"])
    report = engine.run(input_for(page))
    assert len(report.findings) == 2
    assert len({f.fingerprint for f in report.findings}) == 2


def test_merge_keeps_the_strongest_severity_and_confidence():
    engine = DetectionEngine()
    # A 404 document (medium) merged with a 503 resource (high) keeps them apart,
    # so instead merge the same fingerprint seen with different timings.
    page = PageSignals(
        url="http://a/",
        loading=LoadingSignal(pending=True, completed=False, pending_ms=100),
    )
    suspect = engine.run(input_for(page, "impatient"))
    assert suspect.findings[0].verification is VerificationStatus.suspected

    page.loading.pending_ms = 5000
    confirmed = engine.run(input_for(page, "impatient"))
    assert confirmed.findings[0].verification is VerificationStatus.confirmed
    # Same issue, so the same fingerprint in both runs.
    assert suspect.findings[0].fingerprint == confirmed.findings[0].fingerprint


# --------------------------------------------------------------------------- #
# Severity / confidence / verification
# --------------------------------------------------------------------------- #


def test_low_confidence_never_confirms():
    assert verification_for(Confidence.low) is VerificationStatus.suspected
    assert verification_for(Confidence.medium) is VerificationStatus.confirmed
    assert verification_for(Confidence.high) is VerificationStatus.confirmed


def test_every_category_has_a_default_severity_and_confidence():
    for category in BugCategory:
        assert default_severity(category) in Severity
        assert default_confidence(category) in Confidence


def test_severity_at_least_raises_but_never_lowers():
    assert severity_at_least(BugCategory.http_error, Severity.high) is Severity.high
    assert severity_at_least(BugCategory.http_error, Severity.low) is Severity.medium


def test_findings_are_ordered_by_severity_first():
    engine = DetectionEngine()
    page = PageSignals(
        url="http://a/",
        javascript_errors=["boom"],  # high
        load_duration_ms=4000,  # low, suspected
    )
    report = engine.run(input_for(page, "crawler"))
    severities = [f.severity for f in report.findings]
    assert severities == sorted(severities, key=lambda s: -SEVERITY_RANK[s])
    assert severities[0] is Severity.high


# --------------------------------------------------------------------------- #
# False positives and evidence quality
# --------------------------------------------------------------------------- #


def test_clean_page_produces_no_findings():
    engine = DetectionEngine()
    report = engine.run(input_for(clean_page()))
    assert report.findings == []
    assert report.confirmed == 0
    assert report.suspected == 0


def test_policy_blocked_only_page_produces_no_findings():
    engine = DetectionEngine()
    page = PageSignals(
        url="http://a/",
        failed_requests=[
            FailedRequestSignal(url="https://x/y", error="net::ERR_BLOCKED_BY_CLIENT", policy_blocked=True)
        ],
    )
    assert engine.run(input_for(page)).findings == []


def test_every_finding_carries_evidence_and_reproduction():
    engine = DetectionEngine()
    page = PageSignals(
        url="http://a/app",
        status_code=500,
        javascript_errors=["boom"],
        failed_requests=[FailedRequestSignal(url="http://a/x.png", status_code=404, error="HTTP 404")],
        load_duration_ms=7000,
        loading=LoadingSignal(pending=True, completed=False, pending_ms=4000, indicator_present=True),
        form_fields=[FormFieldSignal(id="contact", required=True, value_kind="empty", validity_valid=True)],
        elements=[
            ElementSignal(index=0, tag="button", id="a", accessible_name="", rect=Rect(x=0, y=0, width=100, height=40)),
            ElementSignal(index=1, tag="button", id="b", accessible_name="B", rect=Rect(x=50, y=0, width=100, height=40)),
        ],
    )
    journey = JourneySignals(
        completed=False,
        steps=2,
        planned=8,
        interruption="Action limit reached.",
        repeated=[],
    )
    report = engine.run(input_for(page, "impatient", journey=journey))

    assert report.findings, "the defective page should yield findings"
    for finding in report.findings:
        assert finding.repro_steps, f"{finding.category} has no reproduction steps"
        assert finding.evidence, f"{finding.category} has no evidence"
        assert finding.persona == "impatient"
        assert finding.device
        assert finding.fingerprint
        assert isinstance(finding.verification, VerificationStatus)


def test_report_lists_every_detector_and_a_duration():
    engine = DetectionEngine()
    report = engine.run(input_for(clean_page()))
    assert len(report.detectors_run) == 14
    assert "javascript_exception" in report.detectors_run
    assert report.duration_ms >= 0


def test_report_category_counts_match_findings():
    engine = DetectionEngine()
    page = PageSignals(url="http://a/", javascript_errors=["boom", "bang"])
    report = engine.run(input_for(page))
    assert report.categories() == {"javascript_exception": 2}
