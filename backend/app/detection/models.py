"""Typed contracts shared by every detector and by the orchestrator.

Two layers live here:

* **Observation layer** (:class:`PageSignals` and friends) — a normalised,
  browser-agnostic snapshot of what a page actually did. Detectors only ever
  read these structures, which is what makes them deterministic and testable
  without launching Chromium.
* **Finding layer** (:class:`BugFinding`) — the reportable issue, including its
  stable fingerprint, evidence and reproduction steps.

Nothing in this module performs I/O or touches security policy.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class BugCategory(str, Enum):
    """The taxonomy of issues the engine can report."""

    broken_link = "broken_link"
    http_error = "http_error"
    javascript_exception = "javascript_exception"
    network_failure = "network_failure"
    overlapping_elements = "overlapping_elements"
    obstructed_control = "obstructed_control"
    mobile_overflow = "mobile_overflow"
    missing_accessible_name = "missing_accessible_name"
    keyboard_navigation = "keyboard_navigation"
    invisible_focus = "invisible_focus"
    form_validation = "form_validation"
    stuck_loading = "stuck_loading"
    slow_loading = "slow_loading"
    interrupted_journey = "interrupted_journey"
    repeated_interaction = "repeated_interaction"


class Severity(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"


class Confidence(str, Enum):
    """How strongly the evidence supports the finding.

    ``low`` confidence always downgrades a finding to ``suspected`` — the engine
    never claims a confirmed bug it cannot prove from evidence.
    """

    high = "high"
    medium = "medium"
    low = "low"


class VerificationStatus(str, Enum):
    confirmed = "confirmed"
    suspected = "suspected"
    inconclusive = "inconclusive"
    policy_blocked = "policy_blocked"


# --------------------------------------------------------------------------- #
# Observation layer
# --------------------------------------------------------------------------- #


class Rect(BaseModel):
    """A viewport-relative bounding box in CSS pixels."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    width: float
    height: float

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    def intersection_area(self, other: "Rect") -> float:
        left = max(self.x, other.x)
        top = max(self.y, other.y)
        right = min(self.x + self.width, other.x + other.width)
        bottom = min(self.y + self.height, other.y + other.height)
        if right <= left or bottom <= top:
            return 0.0
        return (right - left) * (bottom - top)


class ElementSignal(BaseModel):
    """A single interactive (or focusable) element captured from the DOM."""

    model_config = ConfigDict(extra="forbid")

    index: int
    tag: str
    id: str = ""
    #: value of ``data-testid``/``data-test`` when the page declares one. This is
    #: the most stable hook a regression test can use, so it is captured
    #: separately from ``id``. Empty when the element has none (Phase 5, additive
    #: and backward compatible: existing signals simply default to "").
    test_id: str = ""
    type: str = ""
    role: str = ""
    accessible_name: str = ""
    text: str = ""
    href: str | None = None
    disabled: bool = False
    visible: bool = True
    tab_index: int = 0
    in_tab_order: bool = True
    has_focus_style: bool = True
    center_covered: bool = False
    covering: str | None = None
    rect: Rect

    @property
    def locator(self) -> str:
        """A stable, human-readable locator used for fingerprints and reports."""
        if self.id:
            return f"#{self.id}"
        if self.role:
            return f"{self.tag}[role={self.role}]"
        if self.type:
            return f"{self.tag}[type={self.type}]"
        return f"{self.tag}:{self.index}"

    @property
    def label(self) -> str:
        return self.accessible_name or self.text or self.id or self.tag


class FailedRequestSignal(BaseModel):
    """A request the browser issued that did not succeed.

    ``policy_blocked`` distinguishes requests MIRROR's own isolation refused
    (e.g. ``ERR_BLOCKED_BY_CLIENT``) from genuine website failures.
    """

    model_config = ConfigDict(extra="forbid")

    url: str
    method: str = "GET"
    status_code: int | None = None
    error: str = ""
    policy_blocked: bool = False


class LoadingSignal(BaseModel):
    """What happened while the page reported itself busy."""

    model_config = ConfigDict(extra="forbid")

    indicator_present: bool = False
    pending: bool = False
    pending_ms: int = 0
    completed: bool = True


class FormFieldSignal(BaseModel):
    """Constraint-validation state of one form control.

    ``expected_valid`` is only populated for controlled fixtures where the
    correct behaviour is known; when it is ``None`` the detector falls back to
    universal HTML rules instead of guessing.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    field_type: str = ""
    required: bool = False
    value_kind: str = "empty"  # "empty" | "filled"
    validity_valid: bool = True
    expected_valid: bool | None = None


class RepeatedSignal(BaseModel):
    """Outcome of repeating one user action more than once."""

    model_config = ConfigDict(extra="forbid")

    target: str
    count: int
    expected: int = 1
    error: str | None = None
    duplicate_requests: int = 0


class JourneySignals(BaseModel):
    """How a scripted persona journey ended."""

    model_config = ConfigDict(extra="forbid")

    completed: bool = True
    steps: int = 0
    planned: int = 0
    interruption: str | None = None
    repeated: list[RepeatedSignal] = Field(default_factory=list)
    duplicate_requests: int = 0


class PageSignals(BaseModel):
    """Normalised snapshot of one observed page/visit."""

    model_config = ConfigDict(extra="forbid")

    url: str
    title: str = ""
    status_code: int = 200
    javascript_errors: list[str] = Field(default_factory=list)
    failed_requests: list[FailedRequestSignal] = Field(default_factory=list)
    internal_links: list[str] = Field(default_factory=list)
    load_duration_ms: int = 0
    load_event_ms: int | None = None
    dom_content_loaded_ms: int | None = None
    device: str = "desktop"
    viewport: dict[str, int] = Field(default_factory=dict)
    elements: list[ElementSignal] = Field(default_factory=list)
    horizontal_overflow_px: int = 0
    loading: LoadingSignal | None = None
    form_fields: list[FormFieldSignal] = Field(default_factory=list)
    focus_order: list[int] = Field(default_factory=list)
    focus_observed: bool = False


class DetectionInput(BaseModel):
    """Everything one detector run needs, for one page or persona visit."""

    model_config = ConfigDict(extra="forbid")

    page: PageSignals
    persona: str = "crawler"
    path: list[str] = Field(default_factory=list)
    journey: JourneySignals | None = None
    screenshot_base64: str | None = None


# --------------------------------------------------------------------------- #
# Finding layer
# --------------------------------------------------------------------------- #


class Evidence(BaseModel):
    """One piece of machine-observable support for a finding."""

    model_config = ConfigDict(extra="forbid")

    kind: str  # screenshot | dom | console | network | timing | focus | metric
    summary: str
    data: dict[str, object] = Field(default_factory=dict)


class ReproductionStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    action: str
    expected: str | None = None
    actual: str | None = None


class BugFinding(BaseModel):
    """A reportable issue.

    ``personas`` and ``locations`` are collections because fingerprint-based
    deduplication merges the same issue observed by several personas or on
    several pages into a single finding.
    """

    model_config = ConfigDict(extra="forbid")

    fingerprint: str
    title: str
    description: str
    category: BugCategory
    severity: Severity
    confidence: Confidence
    verification: VerificationStatus
    url: str
    persona: str
    device: str = "desktop"
    viewport: dict[str, int] = Field(default_factory=dict)
    expected: str | None = None
    actual: str | None = None
    repro_steps: list[ReproductionStep] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    remediation: str = ""
    personas: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    occurrences: int = 1


class DetectionReport(BaseModel):
    """The result of running the engine over one or more inputs."""

    model_config = ConfigDict(extra="forbid")

    findings: list[BugFinding] = Field(default_factory=list)
    detectors_run: list[str] = Field(default_factory=list)
    duration_ms: int = 0

    @property
    def confirmed(self) -> int:
        return sum(1 for f in self.findings if f.verification is VerificationStatus.confirmed)

    @property
    def suspected(self) -> int:
        return sum(1 for f in self.findings if f.verification is VerificationStatus.suspected)

    def categories(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.category.value] = counts.get(finding.category.value, 0) + 1
        return counts
