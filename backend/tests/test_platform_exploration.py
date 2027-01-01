"""Exercise bounded passive BFS and reviewed local state changes."""

import asyncio
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from threading import Thread

import httpx
import pytest

from app.inspection import inspect_root
from app.network import Budget
from app.policy import Blocked, Target
from app.scanner import browser_session, observe, open_page
from app.staging import ReviewedAction, StagingPlan, reviewed_plan, run_reviewed_journey


@pytest.fixture
def website():
    pages = {
        "/": '<a href="/category">Category</a><a href="/category#dup">Again</a>',
        "/category": '<a href="/product">Product</a><a href="/">Home</a>',
        "/product": '<a href="/details">Details</a><a href="/category">Category</a>',
        "/rate-root": '<h1>Catalog</h1><a href="/throttle">Next</a><a href="/product">Product</a>',
        "/throttle": '<h1>Rate limited</h1>',
        "/nofollow": '<meta name="robots" content="noindex, nofollow"><h1>Directory</h1><a href="/product">Product</a>',
        "/challenge": '<title>Verify you are human</title><main><h1>Verify you are human</h1><a href="/product">Next</a></main>',
        "/hash": """<a href="#/shipping">Shipping</a><a href="#anchor">Anchor</a><h1>Store</h1>
          <script>if (location.hash === '#/shipping') {
             document.querySelector('h1').textContent = 'Shipping';
             document.title = 'Shipping';
          }</script>""",
        "/start": '<article><h1>Store</h1><a href="/repeat">Product</a></article>',
        "/delayed-bug": '<h1>Updates</h1><script>setTimeout(() => {throw new Error("Late update failed")}, 2450)</script>',
        "/repeat": "<h1>Catalog</h1>",
        "/one-off": "<h1>Catalog</h1>",
        "/a11y": '<meta name="viewport" content="width=device-width"><main style="width:1350px"><img src="data:image/png;base64,broken"><button></button></main>',
        "/staging": """<button type="button" aria-expanded="false" id="menu">Open menu</button>
          <form><input type="email" required aria-label="Test email"></form>
          <script>document.querySelector('#menu').onclick = function () {
            this.setAttribute('aria-expanded', 'true');
            fetch('/background').catch(() => {});
          };</script>""",
    }
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            payload = pages.get(self.path, "").encode()
            if self.path == "/repeat" or (self.path == "/one-off" and hits.count(self.path) == 1):
                payload += b"<script>throw new Error('Fixture exception')</script>"
            self.send_response(429 if self.path == "/throttle" else 200 if self.path in pages else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", hits
        finally:
            server.shutdown()


@pytest.mark.anyio
async def test_verified_exploration_scans_whole_graph_with_no_caps(website):
    origin, hits = website
    target = Target(httpx.URL(origin + "/"), IPv4Address("127.0.0.1"))
    report = await inspect_root(
        target, follow_links=True,
        adaptive_rendering=True, render_wait_ms=1000,
    )
    assert hits == ["/", "/category", "/product", "/details"]
    assert report.coverage is not None
    # Full scan: every discovered page at every depth is visited; no limits.
    assert report.coverage.visited_pages == 4 and report.coverage.discovered_pages == 4
    assert report.coverage.limits == []
    assert [node.depth for node in report.graph.nodes] == [0, 1, 2, 3]


@pytest.mark.anyio
async def test_reviewed_controls_run_after_pause_and_without_egress(website):
    entry, hits = website
    root = Target(httpx.URL(entry + "/staging"), IPv4Address("127.0.0.1"))
    resumed = asyncio.Event()
    plan = StagingPlan(
        origin=entry, path="/staging", expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        actions=[
            ReviewedAction(role="button", name="Open menu"),
            ReviewedAction(role="textbox", name="Test email", kind="check_required"),
            ReviewedAction(role="button", name="Open menu"),
        ],
    )
    async with browser_session(root) as browser:
        async with open_page(browser, root, Budget()) as (page, network):
            await observe(page, network, crawl=True)
            journey = asyncio.create_task(run_reviewed_journey(page, network, plan, resumed))
            await asyncio.sleep(0.05)
            assert not journey.done()
            resumed.set()
            report = await journey
            assert report.steps[0].state["expanded"] == 1
            assert report.steps[1].state["value_missing"] == 1
            assert report.stopped_by is not None and "already observed" in report.stopped_by
    assert hits == ["/staging"]


def test_staging_requires_exact_https_entry_and_unexpired_review(tmp_path):
    target = Target(httpx.URL("https://staging.example/stable"), IPv4Address("93.184.216.34"))
    plan = StagingPlan(
        origin="https://staging.example", path="/stable",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        actions=[ReviewedAction(role="button", name="Details")],
    )
    path = tmp_path / "plans.json"
    path.write_text("[" + plan.model_dump_json() + "]")
    assert reviewed_plan(path, target) == plan
    with pytest.raises(Blocked):
        reviewed_plan(path, Target(target.url.copy_with(path="/other"), target.address))
    plan.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    path.write_text("[" + plan.model_dump_json() + "]")
    with pytest.raises(Blocked):
        reviewed_plan(path, target)

@pytest.mark.anyio
async def test_tablet_capture_has_axe_rule_evidence_and_viewport(website):
    fixture, _ = website
    report = await inspect_root(
        Target(httpx.URL(fixture + "/a11y"), IPv4Address("127.0.0.1")),
        adaptive_rendering=True, render_wait_ms=1000, device="tablet", check_accessibility=True,
    )
    assert report.device == "tablet" and report.screenshot_base64
    assert report.accessibility is not None
    assert report.accessibility.status == "complete", report.accessibility.reason
    assert any(rule.rule == "image-alt" and rule.elements for rule in report.accessibility.violations)
    overflow = next(item for item in report.findings if item.category == "mobile_overflow")
    assert overflow.viewport["width"] == 820
    assert any(evidence.kind == "screenshot" for evidence in overflow.evidence)


@pytest.mark.anyio
@pytest.mark.parametrize(("path", "result", "generated"), [
    ("/repeat", "reproduced", 1),
    ("/one-off", "not_reproduced", 0),
])
async def test_regression_export_requires_the_same_signal_in_a_fresh_context(
    website, path, result, generated,
):
    fixture, hits = website
    report = await inspect_root(
        Target(httpx.URL(fixture + path), IPv4Address("127.0.0.1")),
        generate_tests=True, adaptive_rendering=True, render_wait_ms=1000,
    )
    assert hits == [path, path]
    assert [(item.status) for item in report.reproduction] == [result]
    assert report.suite is not None and report.suite.generated == generated


@pytest.mark.anyio
async def test_public_spa_hash_routes_are_distinct_and_section_anchors_are_not(website):
    fixture, hits = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/hash"), IPv4Address("127.0.0.1")),
        follow_links=True, adaptive_rendering=True, render_wait_ms=1500,
    )
    assert hits == ["/hash", "/hash"]
    assert [node.url for node in result.graph.nodes] == [fixture + "/hash", fixture + "/hash#/shipping"]
    assert result.routes[0].page.title == "Shipping"
    assert result.routes[0].screenshot_jpeg


@pytest.mark.anyio
async def test_regression_suite_can_include_a_verified_linked_route(website):
    fixture, _ = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/start"), IPv4Address("127.0.0.1")),
        follow_links=True, adaptive_rendering=True, render_wait_ms=1500, generate_tests=True,
    )
    assert result.suite is not None and result.suite.generated == 1
    assert result.suite.tests[0].target_url == fixture + "/repeat"


@pytest.mark.anyio
async def test_public_inspection_reports_human_verification_without_following_challenge_links(website):
    fixture, hits = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/challenge"), IPv4Address("127.0.0.1")),
        follow_links=True, adaptive_rendering=True,
    )
    assert hits == ["/challenge"]
    assert result.graph.nodes[0].state == "blocked"
    assert result.rendering is not None and result.rendering.access_challenge
    assert result.coverage is not None and result.coverage.complete is False


@pytest.mark.anyio
async def test_public_discovery_honors_page_nofollow_directives(website):
    fixture, hits = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/nofollow"), IPv4Address("127.0.0.1")),
        follow_links=True, adaptive_rendering=True, render_wait_ms=1500,
    )
    assert hits == ["/nofollow"]
    assert result.coverage is not None and result.coverage.complete is False
    assert any("nofollow directive" in detail for detail in result.limitations)


@pytest.mark.anyio
async def test_target_rate_limit_stops_passive_crawl(website):
    fixture, hits = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/rate-root"), IPv4Address("127.0.0.1")),
        follow_links=True, max_pages=8, adaptive_rendering=True, render_wait_ms=1500,
    )
    assert hits == ["/rate-root", "/throttle"]
    assert [node.state for node in result.graph.nodes] == ["scanned", "blocked", "discovered"]
    assert result.coverage is not None and result.coverage.limits == ["target rate limit"]


@pytest.mark.anyio
async def test_regression_observation_captures_delayed_uncaught_errors(website):
    fixture, _ = website
    result = await inspect_root(
        Target(httpx.URL(fixture + "/delayed-bug"), IPv4Address("127.0.0.1")),
        adaptive_rendering=True, generate_tests=True,
    )
    assert any("Late update failed" in message for message in result.page.javascript_errors)
    assert result.suite is not None and result.suite.generated == 1
    assert result.reproduction[0].status == "reproduced"
