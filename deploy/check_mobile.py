"""Ephemeral Linux CI client. All browser requests stay on the local gateway."""

import os
import re

import httpx
from playwright.sync_api import expect, sync_playwright

origin = "http://127.0.0.1:3400"
auth = (os.environ["MIRROR_OWNER"], os.environ["CHECK_PASSWORD"])

with httpx.Client(base_url=origin, trust_env=False) as client:
    assert client.get("/scan/new").status_code == 401
    assert client.get("/", auth=(auth[0], "wrong")).status_code == 401
    assert client.post("/", auth=auth).status_code == 403
    assert (
        client.post(
            "/", auth=auth, headers={"Origin": "https://cross.example"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/", auth=auth, headers={"Origin": origin}, content="x" * 16385
        ).status_code
        == 413
    )
    assert (
        client.get("/", auth=auth, headers={"Host": "cross.example"}).status_code == 403
    )
    response = client.get("/scan/new", auth=auth)
    assert (
        response.status_code == 200 and "no-store" in response.headers["cache-control"]
    )
    for name in ("MIRROR_GATEWAY_KEY", "MIRROR_SERVICE_TOKEN", "CHECK_PASSWORD"):
        assert os.environ[name] not in response.text

with sync_playwright() as pw:
    browser = pw.chromium.launch(chromium_sandbox=True)
    try:
        page = browser.new_page(
            http_credentials={
                "username": auth[0],
                "password": auth[1],
                "origin": origin,
            },
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
            service_workers="block",
        )
        page.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page.set_default_timeout(45000)
        page.goto(origin + "/scan/new")
        page.get_by_label("Case", exact=True).wait_for()
        page.locator("main").get_by_text("Local scanner online", exact=True).wait_for()
        page.get_by_role("button", name=re.compile("^Live scan")).click()
        page.get_by_label("Website origin").fill("https://project.example")
        page.get_by_role("button", name="Add website").click()
        page.get_by_text("pending", exact=True).wait_for()
        expect(page.get_by_role("button", name="Inspect homepage")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.get_by_role("button", name="Remove", exact=True).click()
        page.get_by_text("No websites registered yet.").wait_for()
        page.get_by_role("button", name="Back to demonstration").click()
        page.get_by_role("button", name="Run demonstration scan").click()
        page.get_by_role("list", name="Detected issues").wait_for(timeout=150000)
        page.get_by_text("Broken internal link").first.wait_for()
        page.get_by_text("Inspect start page screenshot").click()
        page.wait_for_function(
            "document.querySelector('details img')?.naturalWidth > 0"
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        print(
            "Verified mobile gateway, pending site rejection, removal, fixture findings and screenshot."
        )
    finally:
        browser.close()
