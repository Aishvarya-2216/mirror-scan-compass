"""Per-category test templates.

Each template turns one :class:`BugFinding` into the *structured* ingredients of
a regression test: the actions to replay and the assertions that must hold once
the bug is fixed. A template returns an ``unsupported`` reason instead of a test
whenever the finding's evidence is not strong enough to write a reliable
assertion — that is the mechanism behind "never invent selectors, reproduction
steps or expected behaviour".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..detection.models import BugCategory, BugFinding
from .locators import (
    human,
    input_field_locator,
    select_locator,
)
from .models import (
    ActionKind,
    AssertionKind,
    RegressionAction,
    RegressionAssertion,
)


@dataclass
class TemplateResult:
    """The structured parts of one candidate test, or the reasons it cannot exist."""

    actions: list[RegressionAction] = field(default_factory=list)
    assertions: list[RegressionAssertion] = field(default_factory=list)
    locators: list = field(default_factory=list)
    preconditions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    @property
    def supported(self) -> bool:
        return not self.unsupported


# --------------------------------------------------------------------------- #
# Evidence helpers
# --------------------------------------------------------------------------- #


def _first_data(finding: BugFinding, kind: str, key: str) -> str:
    for evidence in finding.evidence:
        if evidence.kind != kind:
            continue
        value = evidence.data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _has_kind(finding: BugFinding, kind: str) -> bool:
    return any(evidence.kind == kind for evidence in finding.evidence)


def _goto(url: str) -> RegressionAction:
    return RegressionAction(
        kind=ActionKind.goto,
        url=url,
        description=f"Open {url}",
    )


# --------------------------------------------------------------------------- #
# Link / HTTP / network
# --------------------------------------------------------------------------- #


def _link_or_http(finding: BugFinding) -> TemplateResult:
    """Broken links, HTTP errors and transport failures.

    A failure on the *document* is asserted by navigating to it and requiring a
    success response. A failure on a *sub-resource* is asserted by loading the
    page and requiring that the recorded resource request no longer fails.
    """
    result = TemplateResult(preconditions=["The target URL is reachable."])
    resource = _first_data(finding, "network", "url")
    document_scope = (not resource) or resource == finding.url

    result.actions.append(_goto(finding.url))
    if document_scope:
        status = _first_data(finding, "network", "status_code")
        result.assertions.append(
            RegressionAssertion(
                kind=AssertionKind.response_ok,
                expected="The document responds with a 2xx status.",
                description=(
                    f"Navigating to {finding.url} must no longer return HTTP "
                    f"{status or finding.actual or ''}".strip()
                ),
                match=finding.url,
            )
        )
    else:
        result.assertions.append(
            RegressionAssertion(
                kind=AssertionKind.no_failed_requests,
                expected="Every resource requested by the page loads.",
                description=f"The resource {resource} must load successfully.",
                match=resource,
            )
        )
    return result


# --------------------------------------------------------------------------- #
# JavaScript
# --------------------------------------------------------------------------- #


def _javascript_exception(finding: BugFinding) -> TemplateResult:
    message = _first_data(finding, "console", "message") or (finding.actual or "")
    if not message:
        return TemplateResult(
            unsupported=[
                "the finding records no exception message to assert against"
            ]
        )
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.no_console_errors,
                expected="The page loads without uncaught exceptions.",
                description="No uncaught exception may be thrown.",
                match=message,
            )
        ],
        preconditions=["The target URL is reachable."],
    )


# --------------------------------------------------------------------------- #
# Layout / accessibility (element-based)
# --------------------------------------------------------------------------- #


def _obstructed_control(finding: BugFinding) -> TemplateResult:
    choice = select_locator(finding)
    if choice.locator is None:
        return TemplateResult(unsupported=choice.reasons)
    locator = choice.locator
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.locator_visible,
                locator=locator,
                expected="The control is visible.",
                description=f"The control at {human(locator)} is visible.",
            ),
            RegressionAssertion(
                kind=AssertionKind.locator_clickable,
                locator=locator,
                expected="The control receives a click at its centre.",
                description=(
                    f"Nothing covers {human(locator)}; a click reaches the control."
                ),
            ),
        ],
        locators=[locator],
        preconditions=["The target URL is reachable."],
        notes=[f"locator strategy: {locator.strategy.value}"],
    )


def _missing_accessible_name(finding: BugFinding) -> TemplateResult:
    choice = select_locator(finding)
    if choice.locator is None:
        return TemplateResult(unsupported=choice.reasons)
    locator = choice.locator
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.locator_has_accessible_name,
                locator=locator,
                expected="The control exposes an accessible name.",
                description=f"The control at {human(locator)} has a non-empty name.",
            )
        ],
        locators=[locator],
        preconditions=["The target URL is reachable."],
        notes=[f"locator strategy: {locator.strategy.value}"],
    )


def _keyboard_navigation(finding: BugFinding) -> TemplateResult:
    choice = select_locator(finding)
    if choice.locator is None:
        return TemplateResult(unsupported=choice.reasons)
    locator = choice.locator
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.locator_keyboard_focusable,
                locator=locator,
                expected="The control participates in the tab order.",
                description=f"The control at {human(locator)} is keyboard reachable.",
            )
        ],
        locators=[locator],
        preconditions=["The target URL is reachable."],
        notes=[f"locator strategy: {locator.strategy.value}"],
    )


# --------------------------------------------------------------------------- #
# Mobile
# --------------------------------------------------------------------------- #


#: MIRROR's canonical phone viewport, matching the emulation the scanner uses.
MOBILE_VIEWPORT = {"width": 390, "height": 844}

#: A viewport wider than this is not a phone viewport, so it is never used to
#: decide that a page "fits on mobile".
PHONE_MAX_WIDTH = 480


def mobile_viewport(finding: BugFinding) -> dict[str, int]:
    """Return the viewport the mobile-overflow test must run at.

    A ``mobile_overflow`` finding is only produced on a mobile viewport, but the
    recorded width is a measurement: if it is missing or wider than a phone, the
    canonical phone size is used instead, so the test can never pass simply
    because the replay window was wide enough for the buggy content to fit.
    """
    recorded = {key: int(value) for key, value in finding.viewport.items()}
    width = recorded.get("width", 0)
    if finding.device == "mobile" and not 0 < width <= PHONE_MAX_WIDTH:
        return dict(MOBILE_VIEWPORT)
    return recorded or dict(MOBILE_VIEWPORT)


def _mobile_overflow(finding: BugFinding) -> TemplateResult:
    viewport = mobile_viewport(finding)
    width = viewport.get("width", MOBILE_VIEWPORT["width"])
    height = viewport.get("height", MOBILE_VIEWPORT["height"])
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.no_horizontal_overflow,
                expected="The page fits the viewport width.",
                description="The page must not scroll horizontally on mobile.",
                max_overflow_px=1,
            )
        ],
        preconditions=[
            f"The target URL is reachable at a {width}x{height} mobile viewport."
        ],
        notes=[
            "The phone viewport is applied by the runner, not scripted as an "
            "action: resizing an emulated device context after it is created "
            "detaches the mobile layout, which would hide the very overflow this "
            "test regresses."
        ],
    )


# --------------------------------------------------------------------------- #
# Forms
# --------------------------------------------------------------------------- #


def _form_validation(finding: BugFinding) -> TemplateResult:
    field_name = _first_data(finding, "dom", "field")
    required = any(
        evidence.data.get("required") is True for evidence in finding.evidence
    )
    value_kind = _first_data(finding, "dom", "value_kind")
    locator = input_field_locator(field_name)
    if locator is None:
        return TemplateResult(
            unsupported=[
                "the finding records no stable field id or input type to locate"
            ]
        )
    if not required or value_kind not in ("", "empty"):
        return TemplateResult(
            unsupported=[
                "the finding's form rule is not the deterministic "
                "'required field accepts an empty value' case"
            ]
        )
    return TemplateResult(
        actions=[_goto(finding.url)],
        assertions=[
            RegressionAssertion(
                kind=AssertionKind.field_rejects_empty,
                locator=locator,
                expected="An empty value is rejected by a required field.",
                description=(
                    f"The required field at {human(locator)} rejects an empty value."
                ),
            )
        ],
        locators=[locator],
        preconditions=["The target URL is reachable."],
        notes=[f"locator strategy: {locator.strategy.value}"],
    )


# --------------------------------------------------------------------------- #
# Journeys / repeated interaction
# --------------------------------------------------------------------------- #


def _repeated_interaction(finding: BugFinding) -> TemplateResult:
    target = _first_data(finding, "network", "target")
    error = _first_data(finding, "network", "error")
    if not target:
        return TemplateResult(
            unsupported=[
                "the finding records no control target to repeat"
            ]
        )
    locator = input_field_locator(target)  # element id path for plain identifiers
    if locator is None or locator.strategy.value != "element_id":
        return TemplateResult(
            unsupported=[
                f"the recorded control target {target!r} is not a stable element id"
            ]
        )
    actions = [_goto(finding.url)]
    for _ in range(2):
        actions.append(
            RegressionAction(
                kind=ActionKind.click,
                locator=locator,
                description=f"Activate {human(locator)}",
            )
        )
    if error:
        assertion = RegressionAssertion(
            kind=AssertionKind.no_console_errors,
            expected="Repeating the control does not throw.",
            description="Activating the control twice must not raise an error.",
            match=error,
        )
    else:
        assertion = RegressionAssertion(
            kind=AssertionKind.no_duplicate_requests,
            expected="Repeating the control does not duplicate requests.",
            description="Activating the control twice must not repeat a request.",
        )
    return TemplateResult(
        actions=actions,
        assertions=[assertion],
        locators=[locator],
        preconditions=["The target URL is reachable.", "The control can be activated."],
        notes=[f"locator strategy: {locator.strategy.value}"],
    )


def _unsupported(finding: BugFinding, reason: str) -> TemplateResult:
    return TemplateResult(unsupported=[reason])


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #

#: Human title used for the generated test, per category.
TITLES: dict[BugCategory, str] = {
    BugCategory.broken_link: "Broken internal link now resolves",
    BugCategory.http_error: "Page and resources respond without errors",
    BugCategory.network_failure: "Failed resource request now succeeds",
    BugCategory.javascript_exception: "Page loads without uncaught exceptions",
    BugCategory.mobile_overflow: "Mobile layout no longer overflows",
    BugCategory.obstructed_control: "Control is no longer obstructed",
    BugCategory.missing_accessible_name: "Control exposes an accessible name",
    BugCategory.keyboard_navigation: "Control is reachable by keyboard",
    BugCategory.form_validation: "Required field rejects an empty value",
    BugCategory.repeated_interaction: "Repeating a control is safe",
    BugCategory.interrupted_journey: "User journey completes",
    BugCategory.overlapping_elements: "Interactive elements do not overlap",
    BugCategory.invisible_focus: "Focus indicator is visible",
    BugCategory.stuck_loading: "Loading state resolves",
    BugCategory.slow_loading: "Page becomes usable quickly",
}


def build_template(finding: BugFinding) -> TemplateResult:
    """Return the structured test ingredients for ``finding``."""
    category = finding.category

    if category in (
        BugCategory.broken_link,
        BugCategory.http_error,
        BugCategory.network_failure,
    ):
        return _link_or_http(finding)
    if category is BugCategory.javascript_exception:
        return _javascript_exception(finding)
    if category is BugCategory.obstructed_control:
        return _obstructed_control(finding)
    if category is BugCategory.missing_accessible_name:
        return _missing_accessible_name(finding)
    if category is BugCategory.keyboard_navigation:
        return _keyboard_navigation(finding)
    if category is BugCategory.mobile_overflow:
        return _mobile_overflow(finding)
    if category is BugCategory.form_validation:
        return _form_validation(finding)
    if category is BugCategory.repeated_interaction:
        return _repeated_interaction(finding)
    if category is BugCategory.interrupted_journey:
        return _unsupported(
            finding,
            "the finding summarises a journey interruption but does not retain the "
            "ordered action log, so a faithful reproduction cannot be generated "
            "without inventing steps",
        )
    if category in (BugCategory.stuck_loading, BugCategory.slow_loading):
        return _unsupported(
            finding,
            "timing-based findings are environment dependent and cannot be turned "
            "into a stable assertion",
        )
    if category is BugCategory.invisible_focus:
        return _unsupported(
            finding,
            "focus styling is a heuristic measurement, not a stable assertion",
        )
    if category is BugCategory.overlapping_elements:
        return _unsupported(
            finding,
            "overlap is a geometric observation with no stable, browser-agnostic "
            "assertion in the supported set",
        )
    return _unsupported(finding, "no regression template exists for this category")
