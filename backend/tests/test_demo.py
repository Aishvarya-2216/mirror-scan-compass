"""The Phase 6 demonstration surface keeps the same boundary as a live scan.

Two things are checked here, both without launching a browser:

* the *shape* of the surface — one GET that advertises the reviewed fixtures and
  a small POST vocabulary that cannot name a host, an origin or a free-form URL;
* the *boundary* — the same local-only middleware, strict validation, single
  slot and redacted errors that guard ``/api/v1/scan`` also guard
  ``/api/v1/demo/*``.

The browser-backed demonstration itself (a genuine crawl of the two reviewed
trees) is exercised by ``test_demo_scan.py`` on GitHub Actions.
"""

import asyncio

import httpx
import pytest

from app import main
from app.demo import FIXTURE_NAMES

pytestmark = pytest.mark.anyio
FIXTURES = "/api/v1/demo/fixtures"
DEMO_SCAN = "/api/v1/demo/scan"
DEMO_REGRESSION = "/api/v1/demo/regression"
DEMO_REPLAY = "/api/v1/demo/replay"
BODY = {"fixture": "buggy", "path": "/index.html"}


async def test_demo_fixtures_advertise_reviewed_cases(client):
    """The UI labels support from real data, so the list has to be accurate."""
    response = await client.get(FIXTURES)
    assert response.status_code == 200
    payload = response.json()
    assert payload["fixtures"] == list(FIXTURE_NAMES)

    cases = payload["cases"]
    assert {case["name"] for case in cases} == {
        "broken-link",
        "http-response-failure",
        "javascript-exception",
        "obstructed-control",
        "missing-accessible-name",
        "keyboard-navigation",
        "form-validation",
        "mobile-overflow",
    }
    # Every reviewed path is advertised, and each case names a supported
    # category the UI can use to explain what it will reproduce.
    for case in cases:
        assert case["path"].startswith("/")
        assert case["device"] in {"desktop", "mobile"}
        assert case["reproduce"]


async def test_demo_endpoints_are_local_only():
    transport = httpx.ASGITransport(app=main.create_app(), client=("192.0.2.1", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as api:
        for path in (DEMO_SCAN, DEMO_REGRESSION, DEMO_REPLAY):
            response = await api.post(path, json=BODY)
            assert response.status_code == 403
            assert response.json()["detail"] == "Local access only."


@pytest.mark.parametrize(
    ("body", "status"),
    [
        # A caller cannot name a host, an origin or a free-form URL.
        ({"fixture": "buggy", "url": "https://site.invalid"}, 422),
        ({"fixture": "buggy", "path": "https://site.invalid"}, 422),
        # Only the two reviewed trees exist.
        ({"fixture": "reviewed", "path": "/index.html"}, 422),
        ({"fixture": 1, "path": "/index.html"}, 422),
        # Only paths the case file declares may be opened.
        ({"fixture": "buggy", "path": "/../settings.py"}, 422),
        ({"fixture": "buggy", "path": "/etc/passwd"}, 422),
        ({**BODY, "path": "index.html"}, 422),
        # The traversal stays inside the backend's bounds, strictly typed.
        ({**BODY, "max_depth": main.MAX_DEPTH + 1}, 422),
        ({**BODY, "max_depth": -1}, 422),
        ({**BODY, "max_depth": "1"}, 422),
        ({**BODY, "max_pages": 0}, 422),
        ({**BODY, "max_pages": main.MAX_PAGES + 1}, 422),
        ({**BODY, "include_screenshot": "yes"}, 422),
    ],
)
async def test_demo_input_is_strictly_validated(client, body, status):
    response = await client.post(DEMO_SCAN, json=body)
    assert response.status_code == status
    # The caller is told the vocabulary, never an internal detail.
    assert "fixture" in response.text


async def test_demo_rejects_browser_submissions_and_oversized_bodies(client):
    assert (
        await client.post(DEMO_SCAN, json=BODY, headers={"Origin": "http://localhost"})
    ).status_code == 403
    assert (
        await client.post(
            DEMO_SCAN, content=b"x" * 4097, headers={"Content-Type": "application/json"}
        )
    ).status_code == 413


async def test_demo_runs_once_and_redacts_failures(fixture_client, monkeypatch):
    """A second simultaneous demonstration is refused, and a browser failure is
    reported without leaking internal diagnostics."""
    started, finish = asyncio.Event(), asyncio.Event()

    async def blocked(body):
        started.set()
        await finish.wait()
        raise main.BrowserError("private browser diagnostics")

    monkeypatch.setattr(main, "demo_scan", blocked)
    first = asyncio.create_task(fixture_client.post(DEMO_SCAN, json=BODY))
    try:
        await asyncio.wait_for(started.wait(), 2)
        second = await fixture_client.post(DEMO_SCAN, json=BODY)
        assert second.status_code == 429
        assert (await fixture_client.get("/health")).status_code == 200
    finally:
        finish.set()

    response = await first
    assert response.status_code == 502
    assert "private" not in response.text
