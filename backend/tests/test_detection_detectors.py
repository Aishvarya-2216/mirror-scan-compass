"""Unit tests for every detector, using synthetic observations (no browser)."""

from app.detection.detectors import build_detectors
from app.detection.models import (
    BugCategory,
    Confidence,
    DetectionInput,
    ElementSignal,
    FailedRequestSignal,
    FormFieldSignal,
    JourneySignals,
    LoadingSignal,
    PageSignals,
    Rect,
    RepeatedSignal,
    VerificationStatus,
)


def element(index: int = 0, tag: str = "button", **overrides) -> ElementSignal:
    data = {
        "index": index,
        "tag": tag,
        "accessible_name": "Control",
        "rect": Rect(x=0, y=0, width=100, height=40),
    }
    data.update(overrides)
    return ElementSignal(**data)


def make_input(page: PageSignals, **overrides) -> DetectionInput:
    data = {
        "page": page,
        "persona": overrides.pop("persona", "crawler"),
        "path": overrides.pop("path", [page.url]),
    }
    data.update(overrides)
    return DetectionInput(**data)


def detect(detector, data: DetectionInput):
    return detector.detect(data)


def by_name(name: str):
    return next(d for d in build_detectors() if d.name == name)


def categories(findings) -> set[BugCategory]:
    return {finding.category for finding in findings}


# --------------------------------------------------------------------------- #
# Links / HTTP
# --------------------------------------------------------------------------- #


def test_server_error_page_is_reported_as_http_error():
    page = PageSignals(url="http://a/", status_code=503)
    findings = by_name("http_status").detect(make_input(page))
    assert categories(findings) == {BugCategory.http_error}
    assert findings[0].severity.value == "high"


def test_missing_page_reached_by_link_is_a_broken_link():
    page = PageSignals(url="http://a/missing", status_code=404)
    data = make_input(page, path=["http://a/", "http://a/missing"])
    findings = by_name("http_status").detect(data)
    assert categories(findings) == {BugCategory.broken_link}


def test_start_page_404_is_not_a_broken_link():
    page = PageSignals(url="http://a/missing", status_code=404)
    findings = by_name("http_status").detect(make_input(page))
    assert categories(findings) == {BugCategory.http_error}


def test_healthy_page_has_no_status_finding():
    page = PageSignals(url="http://a/", status_code=200)
    assert by_name("http_status").detect(make_input(page)) == []


def test_resource_failures_are_split_by_nature():
    page = PageSignals(
        url="http://a/",
        failed_requests=[
            FailedRequestSignal(url="http://a/x.png", status_code=404, error="HTTP 404"),
            FailedRequestSignal(url="http://a/y.js", error="net::ERR_CONNECTION_RESET"),
        ],
    )
    findings = by_name("network_failure").detect(make_input(page))
    assert categories(findings) == {BugCategory.http_error, BugCategory.network_failure}


def test_policy_blocked_requests_are_not_website_failures():
    page = PageSignals(
        url="http://a/",
        failed_requests=[
            FailedRequestSignal(
                url="https://outside.invalid/x.js",
                error="net::ERR_BLOCKED_BY_CLIENT",
                policy_blocked=True,
            )
        ],
    )
    assert by_name("network_failure").detect(make_input(page)) == []


# --------------------------------------------------------------------------- #
# JavaScript
# --------------------------------------------------------------------------- #


def test_uncaught_exceptions_are_deduplicated():
    page = PageSignals(
        url="http://a/", javascript_errors=["boom", "boom", "bang"]
    )
    findings = by_name("javascript_exception").detect(make_input(page))
    assert len(findings) == 2
    assert all(f.category is BugCategory.javascript_exception for f in findings)


# --------------------------------------------------------------------------- #
# Layout
# --------------------------------------------------------------------------- #


def test_overlapping_controls_are_detected():
    page = PageSignals(
        url="http://a/",
        elements=[
            element(0, id="alpha", rect=Rect(x=0, y=0, width=100, height=40)),
            element(1, id="beta", rect=Rect(x=50, y=0, width=100, height=40)),
        ],
    )
    findings = by_name("overlapping_elements").detect(make_input(page))
    assert len(findings) == 1
    assert findings[0].confidence is Confidence.medium


def test_touching_but_not_overlapping_controls_are_ignored():
    page = PageSignals(
        url="http://a/",
        elements=[
            element(0, id="alpha", rect=Rect(x=0, y=0, width=100, height=40)),
            element(1, id="beta", rect=Rect(x=100, y=0, width=100, height=40)),
        ],
    )
    assert by_name("overlapping_elements").detect(make_input(page)) == []


def test_obstructed_control_is_confirmed():
    page = PageSignals(
        url="http://a/",
        elements=[element(2, id="gamma", center_covered=True, covering="#overlay")],
    )
    findings = by_name("obstructed_control").detect(make_input(page))
    assert categories(findings) == {BugCategory.obstructed_control}
    assert findings[0].verification is VerificationStatus.confirmed


def test_mobile_overflow_only_reported_on_mobile():
    mobile = PageSignals(
        url="http://a/", device="mobile", horizontal_overflow_px=170,
        viewport={"width": 390, "height": 844},
    )
    desktop = PageSignals(
        url="http://a/", device="desktop", horizontal_overflow_px=170,
        viewport={"width": 1440, "height": 900},
    )
    assert categories(by_name("mobile_overflow").detect(make_input(mobile))) == {
        BugCategory.mobile_overflow
    }
    assert by_name("mobile_overflow").detect(make_input(desktop)) == []


# --------------------------------------------------------------------------- #
# Accessibility
# --------------------------------------------------------------------------- #


def test_nameless_control_is_reported():
    page = PageSignals(url="http://a/", elements=[element(0, accessible_name="")])
    findings = by_name("missing_accessible_name").detect(make_input(page))
    assert categories(findings) == {BugCategory.missing_accessible_name}


def test_named_control_is_not_reported():
    page = PageSignals(url="http://a/", elements=[element(0, accessible_name="Save")])
    assert by_name("missing_accessible_name").detect(make_input(page)) == []


def test_control_outside_tab_order_is_reported():
    page = PageSignals(
        url="http://a/",
        elements=[element(3, tag="div", role="button", in_tab_order=False, tab_index=-1)],
    )
    findings = by_name("keyboard_navigation").detect(make_input(page))
    assert categories(findings) == {BugCategory.keyboard_navigation}


def test_invisible_focus_requires_a_focus_observation():
    page = PageSignals(
        url="http://a/",
        focus_observed=True,
        focus_order=[0],
        elements=[element(0, has_focus_style=False)],
    )
    findings = by_name("invisible_focus").detect(make_input(page))
    assert categories(findings) == {BugCategory.invisible_focus}
    assert findings[0].confidence is Confidence.medium

    unobserved = PageSignals(
        url="http://a/", focus_observed=False, elements=[element(0, has_focus_style=False)]
    )
    assert by_name("invisible_focus").detect(make_input(unobserved)) == []


# --------------------------------------------------------------------------- #
# Forms
# --------------------------------------------------------------------------- #


def test_required_field_accepting_empty_value_is_a_bug():
    page = PageSignals(
        url="http://a/",
        form_fields=[
            FormFieldSignal(
                id="contact", field_type="email", required=True,
                value_kind="empty", validity_valid=True,
            )
        ],
    )
    findings = by_name("form_validation").detect(make_input(page))
    assert categories(findings) == {BugCategory.form_validation}


def test_required_field_rejecting_empty_value_is_correct():
    page = PageSignals(
        url="http://a/",
        form_fields=[
            FormFieldSignal(
                id="contact", required=True, value_kind="empty", validity_valid=False
            )
        ],
    )
    assert by_name("form_validation").detect(make_input(page)) == []


def test_controlled_expectation_flags_a_too_strict_field():
    page = PageSignals(
        url="http://a/",
        form_fields=[
            FormFieldSignal(
                id="contact", value_kind="filled", validity_valid=False,
                expected_valid=True,
            )
        ],
    )
    findings = by_name("form_validation").detect(make_input(page))
    assert findings[0].actual is not None


def test_field_without_rules_is_never_guessed_at():
    page = PageSignals(
        url="http://a/",
        form_fields=[FormFieldSignal(id="nickname", value_kind="filled", validity_valid=False)],
    )
    assert by_name("form_validation").detect(make_input(page)) == []


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def test_stuck_loading_is_confirmed_when_it_lasts_long():
    page = PageSignals(
        url="http://a/",
        loading=LoadingSignal(pending=True, completed=False, pending_ms=3000, indicator_present=True),
    )
    findings = by_name("stuck_loading").detect(make_input(page))
    assert categories(findings) == {BugCategory.stuck_loading}
    assert findings[0].verification is VerificationStatus.confirmed


def test_short_pending_state_is_only_suspected():
    page = PageSignals(
        url="http://a/", loading=LoadingSignal(pending=True, completed=False, pending_ms=100)
    )
    findings = by_name("stuck_loading").detect(make_input(page))
    assert findings[0].confidence is Confidence.low
    assert findings[0].verification is VerificationStatus.suspected


def test_finished_loading_is_not_reported():
    page = PageSignals(
        url="http://a/", loading=LoadingSignal(pending=False, completed=True, pending_ms=5000)
    )
    assert by_name("stuck_loading").detect(make_input(page)) == []


def test_slow_loading_confidence_scales_with_duration():
    fast = PageSignals(url="http://a/", load_duration_ms=1000)
    suspect = PageSignals(url="http://a/", load_duration_ms=3500)
    confirmed = PageSignals(url="http://a/", load_duration_ms=7000)
    assert by_name("slow_loading").detect(make_input(fast)) == []
    assert by_name("slow_loading").detect(make_input(suspect))[0].confidence is Confidence.low
    assert (
        by_name("slow_loading").detect(make_input(confirmed))[0].verification
        is VerificationStatus.confirmed
    )


# --------------------------------------------------------------------------- #
# Journeys
# --------------------------------------------------------------------------- #


def test_interrupted_journey_is_reported():
    page = PageSignals(url="http://a/")
    data = make_input(
        page,
        journey=JourneySignals(
            completed=False, steps=3, planned=8, interruption="Action limit reached."
        ),
    )
    findings = by_name("interrupted_journey").detect(data)
    assert categories(findings) == {BugCategory.interrupted_journey}


def test_completed_journey_is_not_reported():
    page = PageSignals(url="http://a/")
    data = make_input(page, journey=JourneySignals(completed=True, steps=4, planned=4))
    assert by_name("interrupted_journey").detect(data) == []


def test_repeated_interaction_with_evidence_is_confirmed():
    page = PageSignals(url="http://a/")
    data = make_input(
        page,
        journey=JourneySignals(
            repeated=[RepeatedSignal(target="preview", count=2, expected=1, error="Duplicate")],
        ),
    )
    findings = by_name("repeated_interaction").detect(data)
    assert findings[0].verification is VerificationStatus.confirmed


def test_repeated_interaction_without_evidence_is_suspected():
    page = PageSignals(url="http://a/")
    data = make_input(
        page, journey=JourneySignals(repeated=[RepeatedSignal(target="preview", count=2)])
    )
    findings = by_name("repeated_interaction").detect(data)
    assert findings[0].verification is VerificationStatus.suspected


def test_single_activation_is_not_reported():
    page = PageSignals(url="http://a/")
    data = make_input(
        page, journey=JourneySignals(repeated=[RepeatedSignal(target="preview", count=1)])
    )
    assert by_name("repeated_interaction").detect(data) == []
