"""Exercise the real UI, server functions, FastAPI and Chromium on loopback."""

import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def service(
    args: list[str], cwd: Path, number: int, env: dict[str, str]
) -> Iterator[None]:
    process = subprocess.Popen(args, cwd=cwd, env=env, start_new_session=True)
    try:
        for _ in range(200):
            if process.poll() is not None:
                raise RuntimeError("Local service failed during startup")
            try:
                with socket.create_connection(("127.0.0.1", number), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.15)
        else:
            raise TimeoutError("Local service did not start")
        yield
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


def open_scan(page: Page, origin: str) -> None:
    page.goto(origin + "/scan/new", wait_until="domcontentloaded", timeout=90000)
    page.get_by_label("Case", exact=True).wait_for()
    page.locator("main").get_by_text("Local scanner online", exact=True).wait_for()


def start(page: Page) -> None:
    page.get_by_role("button", name="Run demonstration scan").click()
    page.get_by_role("button", name="Cancel and stop waiting").wait_for()


def fits(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (
        "Unexpected page overflow"
    )


def journey(page: Page, origin: str, persona: str) -> None:
    open_scan(page, origin)
    fits(page)
    page.get_by_label("Practice journey").select_option(persona)
    start(page)
    page.get_by_role("list", name="Detected issues").wait_for()
    assert "?run=demo-" in page.url
    page.get_by_text("Broken internal link", exact=False).first.wait_for()
    page.get_by_text(f"Persona journey · {persona}").wait_for()
    page.get_by_text(re.compile("2 BFS levels.*1 edges?")).wait_for()
    page.get_by_text("Inspect start page screenshot").click()
    image = page.get_by_alt_text("Start page captured during the crawl")
    expect(image).to_be_visible()
    page.wait_for_function("document.querySelector('details img')?.naturalWidth > 0")
    page.get_by_role("list", name="Generated regression tests").wait_for()
    with page.expect_download() as event:
        page.get_by_role("button", name="Download .spec.ts").click()
    export = event.value
    assert export.suggested_filename.endswith(".spec.ts")
    source = export.path().read_text()
    assert (
        "@playwright/test" in source
        and "/missing.html" in source
        and "expect(" in source
    )
    fits(page)
    page.get_by_role("button", name="Run the replay").click()
    page.get_by_text("8 reproduced the bug", exact=True).wait_for(timeout=195000)
    page.get_by_text("8 passed on the corrected fixture", exact=True).wait_for()
    fits(page)
    print(
        "Verified scan, graph, journey, capture, export and replay",
        persona,
        page.viewport_size,
        flush=True,
    )


def other_states(page: Page, origin: str) -> None:
    # A prefilled URL must never be sent to the scanner without approval,
    # or copied into the address bar by the landing page.
    page.goto(origin + "/", wait_until="networkidle")
    draft = origin + "/draft?fixture_token=private"
    page.get_by_label("Website URL").fill(draft)
    page.get_by_role("button", name="Explore MIRROR").click()
    page.get_by_label("Case", exact=True).wait_for()
    assert "fixture_token" not in page.url
    page.get_by_role("button", name=re.compile("^Live scan")).click()
    expect(page.get_by_label("Website URL")).to_have_value(draft)
    expect(page.get_by_role("button", name="Start live scan")).to_be_disabled()
    open_scan(page, origin)
    page.get_by_label("Maximum depth", exact=False).fill("0")
    start(page)
    page.get_by_text("The crawler stopped on max depth", exact=False).wait_for()
    open_scan(page, origin)
    page.get_by_role("button", name=re.compile("^Corrected tree")).click()
    start(page)
    page.get_by_text("The detection engine reported no issues", exact=False).wait_for()
    open_scan(page, origin)
    before = page.evaluate("JSON.stringify(sessionStorage)")
    start(page)
    page.get_by_role("button", name="Cancel and stop waiting").click()
    page.get_by_text("The run was cancelled", exact=False).wait_for()
    assert page.evaluate("JSON.stringify(sessionStorage)") == before
    # Deliberately lose the local server function connection.
    page.context.set_offline(True)
    try:
        page.get_by_role("button", name="Run demonstration scan").click()
        page.get_by_role("alert").first.wait_for()
    finally:
        page.context.set_offline(False)
    assert page.evaluate("JSON.stringify(sessionStorage)") == before
    print("Verified partial, clean, cancelled and transport-error states", flush=True)


def main() -> None:
    api = port()
    env = dict(
        os.environ,
        MIRROR_ALLOWED_ORIGINS="",
        MIRROR_FIXTURE_PORT="",
        MIRROR_BACKEND_URL=f"http://127.0.0.1:{api}",
        CI="true",
    )
    with service(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api),
            "--no-proxy-headers",
        ],
        ROOT / "backend",
        api,
        env,
    ):
        web = port()
        origin = f"http://127.0.0.1:{web}"
        with (
            service(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(web),
                    "--strictPort",
                ],
                ROOT,
                web,
                env,
            ),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]
            )
            try:
                for width, height, persona in [
                    (1440, 900, "keyboard"),
                    (390, 844, "mobile"),
                ]:
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        is_mobile=width < 500,
                        has_touch=width < 500,
                        service_workers="block",
                    )
                    page.set_default_timeout(35000)
                    page.route(
                        "**/*",
                        lambda route: (
                            route.continue_()
                            if route.request.url.startswith(origin + "/")
                            else route.abort()
                        ),
                    )
                    errors: list[str] = []
                    page.on("pageerror", lambda err: errors.append(str(err)[:200]))
                    try:
                        journey(page, origin, persona)
                        if persona == "mobile":
                            other_states(page, origin)
                        assert not errors, errors
                    except Exception:
                        print(
                            page.locator("body").inner_text(timeout=2000)[:2100], errors
                        )
                        raise
                    finally:
                        page.context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
