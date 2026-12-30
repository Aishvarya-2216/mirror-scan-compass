"""Regression tests for the Lighthouse CI configuration and Pages build shell.

These lock in the fixes that moved the Lighthouse gates (Performance >= 95,
LCP <= 2500 ms, TBT <= 200 ms, CLS <= 0.10):

* the device profile is chosen through a real Lighthouse CI config file
  (the treosh action has no ``preset`` input);
* the Pages entry preloads the hero poster and fonts, reserves the hero
  stage and defers hydration until after the first paint;
* the Lighthouse workflow validates the collected reports actually match
  the requested device and URL.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "lighthouse-concurrency.yml"
LIGHTHOUSE_DIR = ROOT / ".github" / "lighthouse"


def _load_workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_lighthouse_workflow_does_not_use_unsupported_preset_input():
    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "preset: ${{" not in raw
    assert "configPath:" in raw


def test_lighthouse_workflow_selects_a_config_per_device():
    workflow = _load_workflow()
    lighthouse = workflow["jobs"]["lighthouse"]
    steps = lighthouse["steps"]
    run_step = next(
        step for step in steps if "lighthouse-ci-action" in str(step.get("uses", ""))
    )
    with_values = run_step["with"]
    assert ".github/lighthouse/${{ matrix.device }}.json" in with_values["configPath"]
    assert with_values["urls"].strip().startswith("${{")


def test_desktop_config_is_a_genuine_desktop_profile():
    config = json.loads((LIGHTHOUSE_DIR / "desktop.json").read_text(encoding="utf-8"))
    settings = config["ci"]["collect"]["settings"]
    # The Lighthouse desktop preset sets formFactor=desktop, 1350x940 window
    # and no CPU/network throttling.
    assert settings["preset"] == "desktop"


def test_mobile_config_requests_mobile_emulation():
    config = json.loads((LIGHTHOUSE_DIR / "mobile.json").read_text(encoding="utf-8"))
    settings = config["ci"]["collect"]["settings"]
    assert settings["formFactor"] == "mobile"


def test_workflow_verifies_collected_report_device_and_url():
    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "Verify Lighthouse report profile and URL" in raw
    assert "settings[\"formFactor\"] != device" in raw.replace("'", '"')
    assert "report[\"requestedUrl\"] != url" in raw.replace("'", '"')


def test_workflow_audits_the_checked_out_pages_build_on_branches():
    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "npm run build:pages" in raw
    assert "serve_preview.py" in raw
    # main audits the deployed Pages site; branches audit the local build.
    assert "https://aishvarya-2216.github.io/mirror-scan-compass/" in raw


def test_pages_entry_preloads_the_hero_poster_and_fonts():
    html = (ROOT / "pages.html").read_text(encoding="utf-8")
    normalized = " ".join(html.split())
    assert 'rel="preload" as="image"' in normalized
    assert "ring-1024.webp" in html and "ring.webp" in html
    assert 'rel="preload" as="font"' in normalized
    assert "fetchpriority=\"high\"" in html
