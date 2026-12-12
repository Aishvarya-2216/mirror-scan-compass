"""Phase 5 — automatic regression test generation.

Public surface:

- :mod:`app.regression.models` — typed contracts for locators, structured
  actions/assertions and the :class:`GeneratedTest` artefact.
- :mod:`app.regression.locators` — deterministic locator selection.
- :mod:`app.regression.templates` — per-category test templates.
- :mod:`app.regression.actions` — structured action/assertion validation.
- :mod:`app.regression.export` — TypeScript and JSON export utilities.
- :mod:`app.regression.generator` — the generator that ties the above together.
- :mod:`app.regression.replay` — the controlled, data-only replay executor.
- :mod:`app.regression.benchmark` — measured generation/replay quality.

The package turns genuine :class:`~app.detection.models.BugFinding` objects into
executable Playwright regression tests **without any external AI**, and it never
executes generated source code: a test is structured data interpreted by a fixed
interpreter whose only vocabulary is the closed :class:`ActionKind` and
:class:`AssertionKind` enums.
"""

from .actions import is_executable, validate_test
from .benchmark import RegressionCase, load_cases, summarise
from .generator import RegressionGenerator, generate, generate_report
from .locators import LocatorChoice, select_locator
from .models import (
    ActionKind,
    AssertionKind,
    BenchmarkMetrics,
    GeneratedTest,
    GenerationReport,
    GenerationStatus,
    Locator,
    LocatorStrategy,
    RegressionAction,
    RegressionAssertion,
    ReplayOutcome,
    ReplayReport,
    ReplayResult,
    ReplayStatus,
)
from .replay import ReplayExecutor, replay

__all__ = [
    "ActionKind",
    "AssertionKind",
    "BenchmarkMetrics",
    "GeneratedTest",
    "GenerationReport",
    "GenerationStatus",
    "Locator",
    "LocatorChoice",
    "LocatorStrategy",
    "RegressionAction",
    "RegressionAssertion",
    "RegressionCase",
    "RegressionGenerator",
    "ReplayExecutor",
    "ReplayOutcome",
    "ReplayReport",
    "ReplayResult",
    "ReplayStatus",
    "generate",
    "generate_report",
    "is_executable",
    "load_cases",
    "replay",
    "select_locator",
    "summarise",
    "validate_test",
]
