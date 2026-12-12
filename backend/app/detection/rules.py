"""Deterministic severity and confidence rules.

Severity answers "how bad if real"; confidence answers "how sure are we that it
is real". Both are pure functions of the category and the evidence signals, so
two runs over the same observation always classify identically.

The one non-negotiable rule: **low confidence never yields a confirmed bug.**
:func:`verification_for` downgrades it to ``suspected`` instead.
"""

from __future__ import annotations

from .models import BugCategory, Confidence, Severity, VerificationStatus

# Numeric ranks used for deterministic ordering and de-duplication merging.
SEVERITY_RANK: dict[Severity, int] = {
    Severity.critical: 4,
    Severity.high: 3,
    Severity.medium: 2,
    Severity.low: 1,
    Severity.info: 0,
}

CONFIDENCE_RANK: dict[Confidence, int] = {
    Confidence.high: 2,
    Confidence.medium: 1,
    Confidence.low: 0,
}

#: Default severity per category. Detectors may raise it when the evidence is
#: stronger (for example a 5xx versus a 404), but the baseline is fixed here so
#: a new detector cannot silently change the risk model.
DEFAULT_SEVERITY: dict[BugCategory, Severity] = {
    BugCategory.broken_link: Severity.high,
    BugCategory.http_error: Severity.medium,
    BugCategory.javascript_exception: Severity.high,
    BugCategory.network_failure: Severity.medium,
    BugCategory.overlapping_elements: Severity.medium,
    BugCategory.obstructed_control: Severity.high,
    BugCategory.mobile_overflow: Severity.medium,
    BugCategory.missing_accessible_name: Severity.medium,
    BugCategory.keyboard_navigation: Severity.medium,
    BugCategory.invisible_focus: Severity.medium,
    BugCategory.form_validation: Severity.high,
    BugCategory.stuck_loading: Severity.high,
    BugCategory.slow_loading: Severity.low,
    BugCategory.interrupted_journey: Severity.high,
    BugCategory.repeated_interaction: Severity.medium,
}

#: Baseline confidence per category, refined by evidence in the detectors.
DEFAULT_CONFIDENCE: dict[BugCategory, Confidence] = {
    BugCategory.broken_link: Confidence.high,
    BugCategory.http_error: Confidence.high,
    BugCategory.javascript_exception: Confidence.high,
    BugCategory.network_failure: Confidence.medium,
    BugCategory.overlapping_elements: Confidence.medium,
    BugCategory.obstructed_control: Confidence.high,
    BugCategory.mobile_overflow: Confidence.high,
    BugCategory.missing_accessible_name: Confidence.high,
    BugCategory.keyboard_navigation: Confidence.high,
    BugCategory.invisible_focus: Confidence.medium,
    BugCategory.form_validation: Confidence.high,
    BugCategory.stuck_loading: Confidence.high,
    BugCategory.slow_loading: Confidence.low,
    BugCategory.interrupted_journey: Confidence.high,
    BugCategory.repeated_interaction: Confidence.medium,
}


def default_severity(category: BugCategory) -> Severity:
    return DEFAULT_SEVERITY[category]


def default_confidence(category: BugCategory) -> Confidence:
    return DEFAULT_CONFIDENCE[category]


def severity_at_least(category: BugCategory, floor: Severity) -> Severity:
    """Return ``floor`` when it outranks the category default, else the default."""
    base = DEFAULT_SEVERITY[category]
    return floor if SEVERITY_RANK[floor] > SEVERITY_RANK[base] else base


def verification_for(confidence: Confidence) -> VerificationStatus:
    """Map confidence to a verification status.

    Only ``high`` and ``medium`` confidence can be reported as a confirmed bug;
    ``low`` confidence means we are guessing, so the issue is ``suspected``.
    """
    if confidence is Confidence.low:
        return VerificationStatus.suspected
    return VerificationStatus.confirmed


def worse_severity(a: Severity, b: Severity) -> Severity:
    return a if SEVERITY_RANK[a] >= SEVERITY_RANK[b] else b


def stronger_confidence(a: Confidence, b: Confidence) -> Confidence:
    return a if CONFIDENCE_RANK[a] >= CONFIDENCE_RANK[b] else b
