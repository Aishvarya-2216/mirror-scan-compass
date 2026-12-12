"""Typed contracts for Phase 5 — automatic regression test generation.

A :class:`GeneratedTest` is the single artefact the whole phase produces. It is
built from one :class:`~app.detection.models.BugFinding` and contains everything
the specification asks for: a unique test id, the fingerprint of the bug it
regresses, a human title/description, the target URL, preconditions, the
viewport and device it must run at, the persona that found the bug, the recorded
actions, the expected assertions, generated Playwright source, the generation
status, the replay status, the measured execution duration, any failure evidence
and — crucially — the list of conditions that made a finding *unsupported*.

Nothing in this module performs I/O. Both the generator and the replay executor
speak only in these structures, which is what keeps the engine deterministic and
what lets MIRROR guarantee it never executes arbitrary code: the only thing that
ever touches a browser is the small, fixed interpreter in ``replay.py`` that
understands the action and assertion kinds defined here.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..detection.models import BugCategory, Confidence, Severity, VerificationStatus

# --------------------------------------------------------------------------- #
# Locators
# --------------------------------------------------------------------------- #


class LocatorStrategy(str, Enum):
    """Deterministic locator preference. A lower rank always wins.

    The order is the priority the specification requires: a stable test id is
    preferred over an accessible role/name, which is preferred over an
    associated label, then a stable element id, and only then a constrained CSS
    selector. Fragile positional selectors (``button:3``) are never produced.
    """

    test_id = "test_id"
    role_name = "role_name"
    label = "label"
    element_id = "element_id"
    css = "css"


#: Lower is more preferred. Kept explicit so tests can assert the ordering.
LOCATOR_RANK: dict[LocatorStrategy, int] = {
    LocatorStrategy.test_id: 0,
    LocatorStrategy.role_name: 1,
    LocatorStrategy.label: 2,
    LocatorStrategy.element_id: 3,
    LocatorStrategy.css: 4,
}


class Locator(BaseModel):
    """A single, self-describing locator produced by the selection engine.

    The Playwright expression is *derived* from these fields (see ``export.py``
    for TypeScript, ``replay.py`` for the Python equivalent) rather than stored
    as free text, so a locator can never smuggle in code.
    """

    model_config = ConfigDict(extra="forbid")

    strategy: LocatorStrategy
    #: test id value, ARIA role, label text, element id or CSS selector
    value: str
    #: accessible name, only used by the ``role_name`` strategy
    name: str = ""
    #: ``None`` means "not checked yet"; the replay engine fills this in by
    #: counting matches in the real DOM.
    unique: bool | None = None
    note: str = ""

    @property
    def rank(self) -> int:
        return LOCATOR_RANK[self.strategy]


# --------------------------------------------------------------------------- #
# Structured actions and assertions
# --------------------------------------------------------------------------- #


class ActionKind(str, Enum):
    """The closed set of actions a generated test may record."""

    goto = "goto"
    click = "click"
    fill = "fill"
    press = "press"
    wait_for = "wait_for"
    #: resize the viewport before acting (mobile-only regressions)
    set_viewport = "set_viewport"


class AssertionKind(str, Enum):
    """The closed set of assertions the replay engine can evaluate."""

    response_ok = "response_ok"
    no_failed_requests = "no_failed_requests"
    no_console_errors = "no_console_errors"
    locator_visible = "locator_visible"
    locator_clickable = "locator_clickable"
    locator_has_accessible_name = "locator_has_accessible_name"
    locator_keyboard_focusable = "locator_keyboard_focusable"
    field_rejects_empty = "field_rejects_empty"
    no_horizontal_overflow = "no_horizontal_overflow"
    no_duplicate_requests = "no_duplicate_requests"
    page_url_matches = "page_url_matches"


class WaitState(str, Enum):
    attached = "attached"
    visible = "visible"
    detached = "detached"


class RegressionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ActionKind
    locator: Locator | None = None
    #: target URL, for ``goto``
    url: str = ""
    #: value for ``fill``/``press``
    value: str = ""
    #: state for ``wait_for``
    state: Literal["", "visible", "attached", "hidden", "detached"] = ""
    timeout_ms: int = 5000
    description: str = ""


class RegressionAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AssertionKind
    locator: Locator | None = None
    expected: str = ""
    description: str = ""
    #: substring to match (console error text, failed request URL, URL fragment)
    match: str = ""
    #: tolerated horizontal overflow, in CSS pixels
    max_overflow_px: int = 0


# --------------------------------------------------------------------------- #
# Statuses
# --------------------------------------------------------------------------- #


class GenerationStatus(str, Enum):
    generated = "generated"
    unsupported = "unsupported"


class ReplayStatus(str, Enum):
    """Per-test replay status recorded on the generated test itself."""

    not_run = "not_run"
    passed = "passed"
    failed = "failed"
    unsupported = "unsupported"
    inconclusive = "inconclusive"
    error = "error"


class ReplayOutcome(str, Enum):
    """The four outcomes the replay engine reports for one execution."""

    passed = "passed"
    failed = "failed"
    unsupported = "unsupported"
    inconclusive = "inconclusive"


# --------------------------------------------------------------------------- #
# The generated test
# --------------------------------------------------------------------------- #


class GeneratedTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: deterministic identity, e.g. ``regression-broken-link-<fingerprint>``
    test_id: str
    #: fingerprint of the :class:`BugFinding` this test regresses
    bug_fingerprint: str
    category: BugCategory
    severity: Severity
    confidence: Confidence
    verification: VerificationStatus

    title: str
    description: str
    target_url: str
    preconditions: list[str] = Field(default_factory=list)

    viewport: dict[str, int] = Field(default_factory=dict)
    device: str = "desktop"
    persona: str = "crawler"

    locators: list[Locator] = Field(default_factory=list)
    actions: list[RegressionAction] = Field(default_factory=list)
    assertions: list[RegressionAssertion] = Field(default_factory=list)
    playwright_source: str = ""

    generation_status: GenerationStatus = GenerationStatus.generated
    replay_status: ReplayStatus = ReplayStatus.not_run
    execution_duration_ms: int | None = None
    failure_evidence: list[str] = Field(default_factory=list)
    unsupported_conditions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @property
    def supported(self) -> bool:
        return self.generation_status is GenerationStatus.generated


class ReplayResult(BaseModel):
    """Actual evidence from running one generated test against one URL."""

    model_config = ConfigDict(extra="forbid")

    test_id: str
    target_url: str
    outcome: ReplayOutcome
    duration_ms: int
    assertions_run: int = 0
    assertions_passed: int = 0
    failed_assertion: str = ""
    message: str = ""
    #: one line per observed fact (assertion results, console errors, ...)
    evidence: list[str] = Field(default_factory=list)
    console_errors: list[str] = Field(default_factory=list)
    failed_requests: list[str] = Field(default_factory=list)
    #: locator value -> number of matching nodes, for uniqueness validation
    locator_matches: dict[str, int] = Field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Aggregate reports
# --------------------------------------------------------------------------- #


class GenerationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_url: str = ""
    tests: list[GeneratedTest] = Field(default_factory=list)
    findings_total: int = 0
    duration_ms: int = 0

    @property
    def generated(self) -> list[GeneratedTest]:
        return [t for t in self.tests if t.supported]

    @property
    def unsupported(self) -> list[GeneratedTest]:
        return [t for t in self.tests if not t.supported]

    def categories(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for test in self.tests:
            counts[test.category.value] = counts.get(test.category.value, 0) + 1
        return counts


class ReplayReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = ""
    results: list[ReplayResult] = Field(default_factory=list)
    duration_ms: int = 0


class BenchmarkMetrics(BaseModel):
    """Measured (never fabricated) quality of the regression pipeline."""

    model_config = ConfigDict(extra="forbid")

    findings_total: int = 0
    supported_findings: int = 0
    unsupported_findings: int = 0
    tests_generated: int = 0
    executable_tests: int = 0
    bugs_reproduced: int = 0
    corrected_passed: int = 0
    bug_reproduction_rate: float = 0.0
    corrected_pass_rate: float = 0.0
    execution_duration_ms: int = 0
    per_category: dict[str, str] = Field(default_factory=dict)
