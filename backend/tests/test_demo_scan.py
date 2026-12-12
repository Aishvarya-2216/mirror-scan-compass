"""The Phase 6 demonstration surface driven end to end through the HTTP API.

These tests need Chromium, so they run on GitHub Actions; the Windows
development sandbox cannot spawn a browser. They are the *genuine fixture scan
evidence* for Phase 6: every number asserted here comes from a real crawl of the
two reviewed trees served by the backend's own loopback fixture server. Nothing
is canned and nothing is skipped — a missing browser is a genuine failure, the
same as for the rest of the browser-backed suite.
"""

from __future__ import annotations

import pytest

from app.regression import load_cases
from app.demo import FIXTURE_ROOT

pytestmark = pytest.mark.anyio

CASES = load_cases(FIXTURE_ROOT / "cases.json")
DEMO_SCAN = "/api/v1/demo/scan"
DEMO_REGRESSION = "/api/v1/demo/regression"
DEMO_REPLAY = "/api/v1/demo/replay"

#: Categories a human confirmed are present on the buggy trees and whose tests
#: must reproduce the bug there and pass on the corrected trees.
REPRODUCED = {category for case in CASES for category in case.reproduce}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_demo_scan_reports_the_real_bug_categories(client, case):
    """A demo scan of a reviewed path detects the categories it advertises."""
    response = await client.post(
        DEMO_SCAN,
        json={
            "fixture": "buggy",
            "path": case.path,
            "max_depth": case.depth,
            "max_pages": 10,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["fixture"] == "buggy"

    crawl = payload["crawl"]
    assert crawl["start_url"].startswith("http://127.0.0.1:")
    assert crawl["graph"]["nodes"], "the crawler must record at least one page"

    detected = {bug["category"] for bug in crawl["bugs"]}
    assert set(case.expected) <= detected, (
        f"{case.name}: expected {case.expected}, detected {detected}"
    )
    assert payload["suite"]["target_url"] == crawl["start_url"]
    assert payload["suite"]["generated"] + payload["suite"]["unsupported"] == len(
        payload["suite"]["tests"]
    )
    assert payload["duration_ms"] >= 0


async def test_demo_scan_can_attach_a_real_screenshot(client):
    """A screenshot request yields real image bytes from the buggy fixture."""
    response = await client.post(
        DEMO_SCAN,
        json={
            "fixture": "buggy",
            "path": "/js-error.html",
            "max_depth": 0,
            "include_screenshot": True,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    # A real PNG captured by Chromium, not a placeholder string.
    assert payload["screenshot_base64"].startswith("iVBOR")


async def test_demo_regression_generates_a_real_suite(client):
    """The regression endpoint crawls, then exports Playwright source."""
    response = await client.post(
        DEMO_REGRESSION,
        json={"fixture": "buggy", "path": "/js-error.html", "max_depth": 0},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["fixture"] == "buggy"
    assert payload["suite"]["generated"] >= 1
    assert "@playwright/test" in payload["suite"]["playwright_source"]
    assert payload["start_url"].startswith("http://127.0.0.1:")


async def test_demo_replay_reproduces_and_corrects(client):
    """Every test that targets a reproducible bug must fail on the buggy tree and
    pass on the corrected tree — the measured reproduction rate is 1.0."""
    response = await client.post(DEMO_REPLAY, json={})
    assert response.status_code == 200
    payload = response.json()
    assert payload["generated"] >= 1
    assert payload["entries"], "a replay must record at least one executed test"

    reproduced = 0
    corrected = 0
    for entry in payload["entries"]:
        category = entry["test"]["category"]
        if category not in {c.value for c in REPRODUCED}:
            continue
        assert entry["test"]["generation_status"] == "generated"
        assert entry["buggy"]["outcome"] == "failed", (
            f"{category}: expected the buggy tree to fail the test"
        )
        assert entry["corrected"]["outcome"] == "passed", (
            f"{category}: expected the corrected tree to pass the test"
        )
        reproduced += 1
        corrected += 1

    assert reproduced >= 1
    assert corrected == reproduced
