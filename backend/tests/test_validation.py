"""Phase 7 guardrails. All browser targets are served by the local test suite."""

import asyncio
import base64
import struct
from typing import get_args

import httpx
import pytest

from app import main
from app.demo.fixtures import close_site, site
from app.personas.models import PersonaName
from app.regression.export import render_playwright_test
from app.regression.locators import id_selector
from app.regression.models import ActionKind, RegressionAction
from app.regression.replay import _Run, _run_actions
from validation.accuracy import measure, score
from validation.repeat import outcomes

pytestmark = pytest.mark.anyio


async def test_mobile_capture_and_suite_share_one_crawl(client, monkeypatch):
    from app import crawler

    original = crawler.browser_session
    starts = []

    def counted(target):
        starts.append(target)
        return original(target)

    monkeypatch.setattr(crawler, "browser_session", counted)
    response = await client.post(
        "/api/v1/demo/scan",
        json={
            "path": "/mobile.html",
            "include_regression": True,
            "include_screenshot": True,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert len(starts) == 1
    image = base64.b64decode(data["screenshot_base64"])
    assert struct.unpack(">II", image[16:24]) == (390, 844)
    assert data["suite"]["generated"] > 0
    assert {t["bug_fingerprint"] for t in data["suite"]["tests"]} == {
        f["fingerprint"] for f in data["crawl"]["bugs"]
    }


async def test_live_bundle_keeps_permission_and_deduplicates_document(
    sites, fixture_client
):
    request = {
        "url": sites[0].origin + "/crawl/",
        "include_regression": True,
        "max_depth": 3,
        "permission_confirmed": False,
    }
    assert (await fixture_client.post("/api/v1/crawl", json=request)).status_code == 403
    request["permission_confirmed"] = True
    response = await fixture_client.post("/api/v1/crawl", json=request)
    assert response.status_code == 200
    payload = response.json()
    assert payload["suite"]["generated"] > 0
    assert any(bug["category"] == "broken_link" for bug in payload["bugs"])


@pytest.mark.parametrize("name", get_args(PersonaName))
async def test_only_reviewed_personas_execute(client, name):
    response = await client.post("/api/v1/demo/simulate", json={"persona": name})
    assert response.status_code == 200
    data = response.json()
    assert data["persona"] == name and data["seed"] == 7
    assert data["pages"][0]["mode"] == "reviewed_fixture"
    assert data["pages"][0]["observation"]["url"] == site().origin + "/personas/"
    assert 0 < len(data["actions"]) <= data["max_actions"] == 20


@pytest.mark.parametrize(
    "extra",
    [
        {"url": "http://127.0.0.1"},
        {"max_actions": 21},
        {"persona": "unknown"},
        {"actions": ["purchase"]},
    ],
)
async def test_no_persona_target_or_action_override(client, extra):
    response = await client.post(
        "/api/v1/demo/simulate", json={"persona": "normal", **extra}
    )
    assert response.status_code == 422
    assert "127.0.0.1" not in response.text


async def test_demo_and_live_share_one_slot_and_demo_limit(client, monkeypatch):
    started = asyncio.Event()
    cleaned = asyncio.Event()

    async def delayed(_body):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaned.set()

    monkeypatch.setattr(main, "demo_scan", delayed)
    monkeypatch.setattr(main, "DEMO_STARTS_PER_MINUTE", 1)
    # Full scan: there is no demo timeout constant any more.
    assert not hasattr(main, "DEMO_TIMEOUT_SECONDS")
    task = asyncio.create_task(client.post("/api/v1/demo/scan", json={}))
    await asyncio.wait_for(started.wait(), 2)
    live = await client.post(
        "/api/v1/scan", json={"url": "http://local.test", "permission_confirmed": True}
    )
    assert live.status_code == 429
    # Cancelling the demo releases the shared slot and cleans up.
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cleaned.is_set()


async def test_fixture_server_rejects_untrusted_host_and_stops():
    root = site().origin
    async with httpx.AsyncClient(trust_env=False) as client:
        assert (
            await client.get(root + "/personas/", headers={"Host": "foreign.test"})
        ).status_code == 403
        assert (await client.get(root + "/personas/index.html")).status_code == 404
        close_site()
        with pytest.raises(httpx.ConnectError):
            await client.get(root + "/index.html")


async def test_live_focus_events_are_passive():
    from app.demo.api import _approve
    from app.detection.signals import capture_signals
    from app.network import Budget
    from app.scanner import browser_session, observe, open_page

    target = await _approve(site().origin, "/a11y.html")
    async with (
        browser_session(target) as browser,
        open_page(browser, target, Budget()) as (page, net),
    ):
        observed = await observe(page, net, crawl=True)
        await page.evaluate("""() => {
            window.focusCount = 0;
            document.addEventListener("focusin", () => window.focusCount++);
            document.body.innerHTML = '<input type="password" value="private-text">';
        }""")
        signals = await capture_signals(page, observed)
        assert signals.elements[0].accessible_name == ""
        assert "private-text" not in signals.model_dump_json()
        assert (
            not signals.focus_observed and await page.evaluate("window.focusCount") == 0
        )


async def test_press_uses_the_keyboard_api_and_tricky_ids_are_literal():
    from app.demo.api import DemoRunRequest, demo_scan
    from app.regression.models import GenerationStatus

    result = await demo_scan(
        DemoRunRequest(path="/keyboard.html", include_regression=True)
    )
    test = result.suite.tests[0]
    test.actions = [RegressionAction(kind=ActionKind.press, value="Tab")]

    class Keyboard:
        async def press(self, key):
            assert key == "Tab"

    class View:
        keyboard = Keyboard()

    assert await _run_actions(_Run(test), View()) == ""
    assert id_selector("cart.add") == '[id="cart.add"]'
    test.generation_status = GenerationStatus.unsupported
    test.unsupported_conditions = ["unsupported\nsecond line\u2028another"]
    assert all(
        line.startswith("//") for line in render_playwright_test(test).splitlines()
    )


async def test_benchmark_counts_misses_false_alarms_and_runner_errors():
    metrics = score({("one", "a"), ("two", "b")}, {("one", "a"), ("clean", "a")})
    assert metrics == {
        "tp": 1,
        "fp": 1,
        "fn": 1,
        "precision": 0.5,
        "recall": 0.5,
        "f1": 0.5,
    }
    report = {
        "specs": [
            {
                "title": "a",
                "tests": [
                    {
                        "results": [
                            {
                                "status": "failed",
                                "error": {"message": "Browser launch failed"},
                            },
                            {"status": "passed"},
                        ]
                    }
                ],
            }
        ]
    }
    assert outcomes(report) == {"a": ["error", "passed"]}


async def test_labelled_browser_suite():
    report = await measure()
    assert report["pages"] == 20 and report["clean"] == 7
    assert report["all"]["tp"] == 14
    assert report["confirmed_only"]["tp"] == 14
    assert report["false_positives"] == []
    assert report["missed"] == []
    assert ("delay", "slow_loading") in report["confirmed"]
    assert ("busy", "stuck_loading") in report["confirmed"]
    assert ("async", "javascript_exception") in report["confirmed"]
    assert report["categories"]["broken_link"]["tp"] == 1


async def test_cancel_during_driver_startup_reaps_driver(monkeypatch):
    from app import scanner
    from app.demo.api import _approve

    started, ready, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class Driver:
        async def start(self):
            started.set()
            await ready.wait()
            return self

        async def stop(self):
            closed.set()

    monkeypatch.setattr(scanner, "async_playwright", Driver)

    async def boot():
        target = await _approve(site().origin, "/index.html")
        async with scanner.browser_session(target):
            pytest.fail("Cancelled startup must never launch a browser")

    task = asyncio.create_task(boot())
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    await asyncio.sleep(0)
    ready.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()


async def test_benchmark_preserves_elapsed_time_separately_from_stable_scores():
    from app.detection.benchmark import BenchmarkResult

    first = BenchmarkResult(true_positives=1, duration_ms=1)
    second = first.model_copy(update={"duration_ms": 12})
    assert first.summary() == second.summary()
    assert first.summary(include_timing=True)["duration_ms"] == 1
    assert second.model_dump()["duration_ms"] == 12
    assert first.summary() != first.model_copy(update={"false_positives": 1}).summary()


async def test_replay_refuses_non_fixture_before_launch():
    from ipaddress import IPv4Address

    from app.policy import Blocked, Target, parse_url
    from app.regression.replay import ReplayExecutor

    target = Target(parse_url("https://fixture.invalid/"), IPv4Address("192.0.2.1"))
    with pytest.raises(Blocked):
        async with ReplayExecutor(target):
            pytest.fail("Replay may only start on loopback")
