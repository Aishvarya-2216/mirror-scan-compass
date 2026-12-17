"""JSON contracts and server-controlled bounds for MIRROR's local API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .detection.models import BugFinding

MAX_URL_LENGTH = 2048
MAX_DEPTH = 4
MAX_PAGES = 20


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    permission_confirmed: bool


class CrawlRequest(ScanRequest):
    include_regression: bool = False
    max_depth: int = Field(default=2, ge=0, le=MAX_DEPTH)
    max_pages: int = Field(default=10, ge=1, le=MAX_PAGES)


class FailedRequest(BaseModel):
    policy_blocked: bool = False
    url: str
    method: str
    status_code: int | None = None
    error: str


class PageObservation(BaseModel):
    url: str
    title: str
    status_code: int
    internal_links: list[str]
    route_discovery_limited: bool = False
    links_nofollow: bool = False
    javascript_errors: list[str]
    failed_requests: list[FailedRequest]
    load_duration_ms: int = Field(ge=0)


class ScanResult(PageObservation):
    screenshot_base64: str = Field(description="Base64-encoded viewport PNG")


NodeState = Literal["discovered", "scanned", "failed", "blocked", "limited"]


class Node(BaseModel):
    url: str
    depth: int
    state: NodeState = "discovered"
    status_code: int | None = None


class Edge(BaseModel):
    source: str
    target: str


class NavigationGraph(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


FindingKind = Literal[
    "broken_link",
    "http_error",
    "javascript_error",
    "network_error",
    "blocked_request",
    "interaction",
    "accessibility",
    "layout",
    "loading",
]


class Finding(BaseModel):
    kind: FindingKind
    url: str
    message: str
    status_code: int | None = None
    path: list[str] = Field(description="First shortest path to the affected page")


Limit = Literal["max_depth", "max_pages", "requests", "bytes"]


class CrawlResult(BaseModel):
    start_url: str
    graph: NavigationGraph
    pages: list[PageObservation]
    findings: list[Finding]
    limits_reached: list[Limit]
    requests_used: int
    response_bytes: int
    # Phase 4: advanced, evidence-based findings from the detection engine. The
    # Phase 3 ``findings`` list above is unchanged for backward compatibility.
    bugs: list[BugFinding] = Field(default_factory=list)
