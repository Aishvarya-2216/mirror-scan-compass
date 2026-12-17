"""Typed contracts and orchestration for MIRROR's demonstration endpoints.

Phase 6 adds exactly one new backend surface: a demonstration API that operates
**only** on the reviewed regression trees and the separate trail library. It never
accepts a caller-supplied host or origin — the fixture server's loopback origin
is the only target it can build — so the demo cannot be repurposed into a
scanner for arbitrary websites.

The demo reuses the same engines as other scans.

* :func:`app.crawler.crawl` performs the bounded traversal and detection,
* :func:`app.regression.api.build_suite` turns the detected bugs into tests,
* :class:`app.regression.replay.ReplayExecutor` replays the structured tests on
  both trees to prove the buggy build fails and the corrected build passes.

Nothing here fabricates a result: every field comes from a real Chromium run.
"""

from __future__ import annotations

from enum import Enum
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..crawler import crawl
from ..detection.models import BugFinding
from ..models import MAX_DEPTH, MAX_PAGES, CrawlResult
from ..personas.engine import simulate
from ..personas.models import (
    MAX_ACTIONS,
    PersonaName,
    SimulationRequest,
    SimulationResult,
)
from ..policy import Policy, Target, parse_url
from ..regression import (
    GeneratedTest,
    ReplayExecutor,
    ReplayResult,
    generate,
    load_cases,
)
from ..regression.api import RegressionSuite, build_suite
from .fixtures import FIXTURE_NAMES, FIXTURE_ROOT, site

CASES_FILE = FIXTURE_ROOT / "cases.json"

#: The reviewed cases, keyed by the path they are served at.
CASES = load_cases(CASES_FILE)
CASE_BY_PATH = {case.path: case for case in CASES}

#: Paths the demo may open. They come from the reviewed case file, so a caller
#: cannot ask the fixture server for an arbitrary file.
REVIEWED_PATHS: frozenset[str] = frozenset(CASE_BY_PATH) | {"/index.html"}


def _device(path: str) -> str:
    """The viewport a reviewed path must be exercised at.

    Mobile overflow is only meaningful on a phone viewport, so the device comes
    from the reviewed case rather than from the caller — the demo cannot be
    tricked into measuring a desktop page at phone dimensions or vice versa.
    """
    case = CASE_BY_PATH.get(path)
    return case.device if case else "desktop"


class DemoFixture(str, Enum):
    """One of the two reviewed demonstration trees."""

    buggy = "buggy"
    corrected = "corrected"


class DemoCase(BaseModel):
    """A reviewed fixture pair the demo can reproduce, as advertised to the UI."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    path: str
    device: str = "desktop"
    reproduce: list[str] = Field(default_factory=list)


class DemoFixtureList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixtures: list[DemoFixture]
    cases: list[DemoCase]


class DemoRunRequest(BaseModel):
    """The whole vocabulary a caller has: which reviewed tree, how far, and a
    reviewed path. There is no host, no origin and no free-form URL."""

    model_config = ConfigDict(extra="forbid", strict=True)

    fixture: DemoFixture = DemoFixture.buggy
    path: str = "/index.html"
    max_depth: int = Field(default=1, ge=0, le=MAX_DEPTH)
    max_pages: int = Field(default=10, ge=1, le=MAX_PAGES)
    include_screenshot: bool = False
    include_regression: bool = False

    @field_validator("fixture", mode="before")
    @classmethod
    def known_fixture(cls, value: object) -> object:
        # Strict mode would demand a ``DemoFixture`` instance, but the wire
        # format is the plain string. Resolve it here so only a reviewed tree
        # name is accepted and anything else fails validation.
        if isinstance(value, DemoFixture):
            return value
        if isinstance(value, str):
            try:
                return DemoFixture(value)
            except ValueError as exc:
                raise ValueError("Unknown demonstration fixture.") from exc
        return value

    @field_validator("path")
    @classmethod
    def reviewed_path(cls, value: str) -> str:
        if value not in REVIEWED_PATHS:
            raise ValueError("Unknown demonstration path.")
        return value


class DemoScanResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixture: DemoFixture
    crawl: CrawlResult
    screenshot_base64: str = ""
    suite: RegressionSuite | None = None
    duration_ms: int


class DemoRegressionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixture: DemoFixture
    start_url: str
    bugs: list[BugFinding] = Field(default_factory=list)
    suite: RegressionSuite
    duration_ms: int


class DemoReplayEntry(BaseModel):
    """One generated test, replayed on both trees from the same origin."""

    model_config = ConfigDict(extra="forbid")

    test: GeneratedTest
    buggy: ReplayResult
    corrected: ReplayResult


class DemoReplayResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_url: str = ""
    generated: int = 0
    unsupported: int = 0
    entries: list[DemoReplayEntry] = Field(default_factory=list)
    duration_ms: int


def list_fixtures() -> DemoFixtureList:
    """Describe the reviewed fixtures so the UI can label support truthfully."""
    return DemoFixtureList(
        fixtures=[DemoFixture(name) for name in FIXTURE_NAMES],
        cases=[
            DemoCase(
                name=case.name,
                description=case.description,
                path=case.path,
                device=case.device,
                reproduce=[category.value for category in case.reproduce],
            )
            for case in CASES
        ],
    )


def _fixture_root(name: DemoFixture) -> str:
    live = site()
    live.use(name.value)
    return live.origin


async def _approve(root: str, path: str) -> Target:
    """Approve one reviewed fixture path through the normal policy pathway.

    The origin is fed to the policy as the trusted fixture origin, so the
    returned :class:`~app.policy.Target` is produced by exactly the same code a
    live scan uses — the demo does not bypass origin allowlisting.
    """
    policy = Policy(allowed_origins=frozenset(), fixture_origin=root)
    return await policy.approve(parse_url(root + path))


class DemoPersonaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    persona: PersonaName


async def demo_persona(body: DemoPersonaRequest) -> SimulationResult:
    """The same reviewed trail library for both trees. No URL or action input."""
    target = await _approve(site().origin, "/personas/")
    options = SimulationRequest(
        url=str(target.url),
        permission_confirmed=True,
        persona=body.persona,
        seed=7,
        max_actions=MAX_ACTIONS,
    )
    return await simulate(target, options)


async def demo_scan(body: DemoRunRequest) -> DemoScanResult:
    started = perf_counter()
    root = _fixture_root(body.fixture)
    target = await _approve(root, body.path)
    screenshots: list[str] = []
    result = await crawl(
        target,
        max_depth=body.max_depth,
        max_pages=body.max_pages,
        mobile=_device(body.path) == "mobile",
        probe_focus=True,
        render_wait_ms=3_000,
        on_start_screenshot=screenshots.append if body.include_screenshot else None,
    )

    return DemoScanResult(
        fixture=body.fixture,
        crawl=result,
        screenshot_base64=screenshots[0] if screenshots else "",
        suite=build_suite(result.bugs, result.start_url)
        if body.include_regression
        else None,
        duration_ms=int((perf_counter() - started) * 1000),
    )


async def demo_regression(body: DemoRunRequest) -> DemoRegressionResult:
    started = perf_counter()
    root = _fixture_root(body.fixture)
    target = await _approve(root, body.path)
    result = await crawl(
        target,
        max_depth=body.max_depth,
        max_pages=body.max_pages,
        mobile=_device(body.path) == "mobile",
        probe_focus=True,
    )
    return DemoRegressionResult(
        fixture=body.fixture,
        start_url=result.start_url,
        bugs=result.bugs,
        suite=build_suite(result.bugs, result.start_url),
        duration_ms=int((perf_counter() - started) * 1000),
    )


async def demo_replay(max_pages: int = MAX_PAGES) -> DemoReplayResult:
    try:
        return await _replay_cases(max_pages)
    finally:
        site().use(DemoFixture.buggy.value)


async def _replay_cases(max_pages: int) -> DemoReplayResult:
    """Generate tests from the buggy tree, then replay each on both trees.

    The traversal mirrors the Phase 5 evidence exactly: each reviewed case is
    crawled on the buggy build, the detected findings are turned into structured
    tests, and every test is replayed against the buggy build (it must fail) and
    the corrected build (it must pass) — served from the same origin.
    """
    started = perf_counter()
    live = site()
    entries: list[DemoReplayEntry] = []
    generated = 0
    unsupported = 0
    target_url = ""

    for case in CASES:
        live.use(DemoFixture.buggy.value)
        target = await _approve(live.origin, case.path)
        result = await crawl(
            target,
            max_depth=case.depth,
            max_pages=max_pages,
            mobile=case.device == "mobile",
            probe_focus=True,
        )
        target_url = result.start_url or live.origin
        findings = [bug for bug in result.bugs if bug.category in case.expected]
        tests = [generate(finding) for finding in findings]

        async with ReplayExecutor(target) as executor:
            for test in tests:
                if test.supported:
                    generated += 1
                else:
                    unsupported += 1
                live.use(DemoFixture.buggy.value)
                buggy = await executor.run(test)
                live.use(DemoFixture.corrected.value)
                corrected = await executor.run(test)
                entries.append(
                    DemoReplayEntry(test=test, buggy=buggy, corrected=corrected)
                )

    return DemoReplayResult(
        target_url=target_url,
        generated=generated,
        unsupported=unsupported,
        entries=entries,
        duration_ms=int((perf_counter() - started) * 1000),
    )
