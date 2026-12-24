"""Regression guards for Phase B3 public-practice scope and dependency policy."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from app.network import is_auth_sdk_origin, is_auth_sdk_blocked_path

MANIFEST = Path(__file__).resolve().parents[2] / "deploy" / "benchmark" / "authorized-public-practice.json"

EXPECTED_URLS = {
    "https://automationexercise.com/products",
    "https://automationintesting.online/",
    "https://books.toscrape.com/",
    "https://demo.playwright.dev/todomvc/",
    "https://ecommerce-playground.lambdatest.io/",
    "https://example.cypress.io/commands/querying",
    "https://kitchen.applitools.com/",
    "https://play1.automationcamp.ir/",
    "https://practice.expandtesting.com/dynamic-content",
    "https://quotes.toscrape.com/js/",
    "https://selectorshub.com/xpath-practice-page/",
    "https://testpages.eviltester.com/pages/css/css-media-query/css-media-queries-instructions/",
    "https://the-internet.herokuapp.com/broken_images",
    "https://uitestingplayground.com/animation",
    "https://www.automationtesting.co.uk/",
    "https://www.globalsqa.com/angularJs-protractor/SearchFilter/",
    "https://www.qa-practice.com/elements/input/simple",
    "https://www.selenium.dev/selenium/web/web-form.html",
}


def test_public_manifest_preserves_the_authorized_target_scope():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert len(manifest) == 18
    assert {entry["url"] for entry in manifest} == EXPECTED_URLS
    for entry in manifest:
        assert entry["permission_source"].startswith("https://")
        assert entry["permission_basis"]
        assert isinstance(entry["max_depth"], int) and entry["max_depth"] >= 0


def test_public_manifest_dependencies_are_explicit_bounded_non_auth_origins():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for entry in manifest:
        dependencies = entry.get("approved_dependencies", [])
        assert len(dependencies) <= 5, entry["url"]
        assert len(dependencies) == len(set(dependencies)), entry["url"]
        for dependency in dependencies:
            assert re.fullmatch(r"https://[^\s/?#]+", dependency), (entry["url"], dependency)
            parsed = urlsplit(dependency)
            origin = f"https://{parsed.netloc}"
            assert not is_auth_sdk_origin(origin), (entry["url"], dependency)
            assert not is_auth_sdk_blocked_path(parsed.path or "/"), (entry["url"], dependency)
