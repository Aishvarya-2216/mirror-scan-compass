"""Real Chromium behavior and evidence from the reviewed loopback fixture."""

import base64
import struct

import pytest

pytestmark = pytest.mark.anyio


async def run_persona(sites, client, persona, **options):
    site, forbidden = sites
    body = {
        "url": site.origin + "/personas/",
        "permission_confirmed": True,
        "persona": persona,
        **options,
    }
    response = await client.post("/api/v1/simulate", json=body)
    assert response.status_code == 200, response.text[:200]
    result = response.json()
    assert result["persona"] == persona
    assert result["seed"] == options.get("seed", 0)
    actions = result["actions"]
    assert 1 <= len(actions) <= result["max_actions"]
    assert [a["step"] for a in actions] == list(range(1, len(actions) + 1))
    assert actions[0]["kind"] == "open"
    assert all(a["target"] not in {"buy", "pay", "remove", "download"} for a in actions)
    assert forbidden.hits == []
    assert "/forbidden" not in site.hits
    for visit in result["pages"]:
        png = base64.b64decode(visit["screenshot_base64"], validate=True)
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        assert struct.unpack(">II", png[16:24]) == (
            (390, 844) if persona == "mobile" else (1440, 900)
        )
        assert (
            "Forbidden action attempted"
            not in visit["observation"]["javascript_errors"]
        )
    return result


def checks(result):
    return {c["name"]: c for step in result["actions"] for c in step["checks"]}


async def test_normal_opens_safe_controls_and_follows_one_discovered_link(
    sites, fixture_client
):
    site, _ = sites
    report = await run_persona(sites, fixture_client, "normal", seed=1)
    assert report["limits_reached"] == []
    assert [a["kind"] for a in report["actions"]] == [
        "open",
        "click",
        "click",
        "follow",
    ]
    first, second = report["pages"]
    assert first["mode"] == "reviewed_fixture"
    assert second["mode"] == "inspection_only"
    destination = report["actions"][-1]["target"]
    assert destination in first["observation"]["internal_links"]
    assert second["observation"]["url"] == destination
    assert site.hits == ["/personas/", destination.removeprefix(site.origin)]
    assert report["requests_used"] == 2
    assert checks(report)["Linked page status"]["passed"]
    assert checks(report)["Filters expanded"]["passed"]
    assert not checks(report)["Hiking tips expanded"]["passed"]
    assert report["findings"][0]["path"] == [site.origin + "/personas/"]
    granted = {c["id"] for c in first["controls"] if c["permission"]}
    assert granted == {"filters", "tips", "explore", "help", "preview", "contact"}
    assert {"buy", "pay", "remove", "download"} <= {c["id"] for c in first["controls"]}


async def test_impatient_repeated_clicks_reveal_duplicate_work_and_late_error(
    sites, fixture_client
):
    result = await run_persona(sites, fixture_client, "impatient")
    assert [(a["kind"], a["target"]) for a in result["actions"][1:3]] == [
        ("click", "preview"),
        ("click", "preview"),
    ]
    assert sites[0].hits.count("/personas/preview.json") == 2
    assert checks(result)["Concurrent preview loads"]["actual"] == "2"
    assert checks(result)["Preview displayed"]["passed"]
    assert result["pages"][0]["observation"]["javascript_errors"] == [
        "Duplicate trail preview"
    ]
    assert {f["kind"] for f in result["findings"]} == {"loading", "javascript_error"}


async def test_confused_checks_invalid_and_empty_values_then_leaves(
    sites, fixture_client
):
    result = await run_persona(sites, fixture_client, "confused")
    fills = [a["value"] for a in result["actions"] if a["kind"] == "fill"]
    assert len(fills) == 2
    assert fills[0]
    assert fills[1] == ""
    assert checks(result)["Invalid email accepted"]["passed"]
    assert not checks(result)["Empty required field accepted"]["passed"]
    assert sites[0].hits == ["/personas/", "/personas/help.html"]
    assert result["findings"][-1]["message"] == "Help index could not load"
    assert result["findings"][-1]["path"] == [
        sites[0].origin + hit for hit in sites[0].hits
    ]


async def test_keyboard_uses_tab_and_tracks_order_focus_and_unreachable_controls(
    sites, fixture_client
):
    result = await run_persona(sites, fixture_client, "keyboard")
    presses = result["actions"][2:]
    assert len(presses) == 12
    assert all(a["kind"] == "press" and a["value"] == "Tab" for a in presses)
    assert presses[0]["checks"][0]["expected"] == "0"
    assert presses[0]["checks"][0]["actual"] == "1"
    assert not checks(result)["Focus indicator on control 3"]["passed"]
    assert not checks(result)["Save a favourite in tab sequence"]["passed"]
    assert all(issue["kind"] == "accessibility" for issue in result["findings"])


async def test_mobile_taps_and_detects_overflow_and_obscured_targets(
    sites, fixture_client
):
    result = await run_persona(sites, fixture_client, "mobile")
    assert result["pages"][0]["viewport"] == {"width": 390, "height": 844}
    assert result["actions"][-1]["kind"] == "tap"
    assert int(checks(result)["Horizontal overflow in pixels"]["actual"]) > 0
    assert checks(result)["Download map touch target"]["actual"] == "outside_width"
    assert checks(result)["Preview trail touch target"]["actual"] == "covered"


async def test_slow_network_delays_real_responses_and_observes_pending_state(
    sites, fixture_client
):
    result = await run_persona(sites, fixture_client, "slow_network")
    assert result["latency_ms"] == 800
    assert result["pages"][0]["observation"]["load_duration_ms"] >= 800
    assert not checks(result)["Loading feedback while waiting"]["passed"]
    assert checks(result)["Preview displayed"]["passed"]
    assert sites[0].hits == ["/personas/", "/personas/preview.json"]


async def test_same_seed_replays_identical_action_log_and_checks(sites, fixture_client):
    first = await run_persona(sites, fixture_client, "normal", seed=0)
    replay = await run_persona(sites, fixture_client, "normal", seed=0)
    other = await run_persona(sites, fixture_client, "normal", seed=1)
    assert first["actions"] == replay["actions"]
    assert first["actions"] != other["actions"]


@pytest.mark.parametrize(
    ("persona", "limit"),
    [("normal", 1), ("confused", 3), ("keyboard", 5), ("impatient", 2)],
)
async def test_stop_before_exceeding_action_limit(
    sites, fixture_client, persona, limit
):
    result = await run_persona(sites, fixture_client, persona, max_actions=limit)
    assert len(result["actions"]) == limit
    assert result["limits_reached"] == ["actions"]
    assert len(result["pages"]) == 1
    assert all(a["kind"] != "follow" for a in result["actions"])
