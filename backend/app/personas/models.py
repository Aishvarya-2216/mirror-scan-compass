"""Public API and evidence collected during one persona run."""

from typing import Literal

from pydantic import BaseModel, Field

from ..detection.models import BugFinding
from ..models import Finding, PageObservation, ScanRequest

PersonaName = Literal[
    "normal", "impatient", "confused", "keyboard", "mobile", "slow_network"
]
MAX_ACTIONS = 20


class SimulationRequest(ScanRequest):
    persona: PersonaName
    seed: int = Field(default=0, ge=0, le=2**32 - 1)
    max_actions: int = Field(default=16, ge=1, le=MAX_ACTIONS)


class Control(BaseModel):
    """A rendered control. Only the server assigns permission to interact."""

    index: int
    id: str
    tag: str
    type: str
    label: str
    href: str | None
    disabled: bool
    tab_index: int
    position: Literal["visible", "outside_width", "covered", "offscreen"]
    permission: Literal["toggle", "preview", "email", "follow"] | None = None


class Check(BaseModel):
    name: str
    expected: str
    actual: str

    passed: bool


ActionKind = Literal[
    "open", "inspect", "click", "tap", "fill", "press", "wait", "follow"
]


class Action(BaseModel):
    step: int
    url: str
    kind: ActionKind
    target: str
    value: str | None = None
    checks: list[Check] = Field(default_factory=list)


class Visit(BaseModel):
    observation: PageObservation
    mode: Literal["reviewed_fixture", "inspection_only"]
    viewport: dict[str, int]
    controls: list[Control]
    screenshot_base64: str


class SimulationResult(BaseModel):
    persona: PersonaName
    seed: int
    max_actions: int
    latency_ms: int
    pages: list[Visit] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    # Phase 4: advanced findings from the detection engine. The Phase 3
    # ``findings`` list above is unchanged for backward compatibility.
    bugs: list[BugFinding] = Field(default_factory=list)
    limits_reached: list[Literal["actions", "requests", "bytes"]] = Field(
        default_factory=list
    )
    requests_used: int = 0
    response_bytes: int = 0
