"""Phase 6 — the controlled demonstration surface.

This package owns MIRROR's "one-click demo": the two reviewed fixture trees that
already back the Phase 5 regression tests, served behind a single fixed loopback
origin that only this backend controls. It exposes them through typed
request/response contracts in :mod:`app.demo.api` so the frontend can drive a
genuine scan, see the real detected issues and compare the buggy build with the
corrected one.

The surface is deliberately tiny and non-configurable: a caller may pick one of
two reviewed trees and a bounded traversal, and nothing else. It cannot be used
to reach an arbitrary host, so it does not widen MIRROR's security boundary.
"""

from .api import (
    DemoCase,
    DemoFixture,
    DemoFixtureList,
    DemoRegressionResult,
    DemoReplayEntry,
    DemoReplayResult,
    DemoRunRequest,
    DemoScanResult,
    demo_regression,
    demo_replay,
    demo_scan,
    list_fixtures,
)
from .fixtures import FIXTURE_NAMES, FIXTURE_ROOT, DemoFixtureSite, site

__all__ = [
    "FIXTURE_NAMES",
    "FIXTURE_ROOT",
    "DemoCase",
    "DemoFixture",
    "DemoFixtureList",
    "DemoFixtureSite",
    "DemoRegressionResult",
    "DemoReplayEntry",
    "DemoReplayResult",
    "DemoRunRequest",
    "DemoScanResult",
    "demo_regression",
    "demo_replay",
    "demo_scan",
    "list_fixtures",
    "site",
]
