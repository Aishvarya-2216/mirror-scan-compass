"""Browser and evidence checks using only repository-owned fixture documents."""

import asyncio

import pytest

from app.inspection import inspect_root
from app.policy import Policy, parse_url


@pytest.mark.anyio
async def test_mobile_export_is_derived_from_real_layout(sites):
    site, other = sites
    target = await Policy.from_env().approve(
        parse_url(site.origin + "/regression/buggy/mobile.html")
    )
    result = await inspect_root(target, mobile=True, generate_tests=True)
    assert result.mobile and not result.limitations
    assert result.suite is not None and result.suite.generated == 1
    assert "width: 390" in result.suite.playwright_source
    assert result.suite.tests[0].bug_fingerprint in [
        f.fingerprint for f in result.findings
    ]
    assert result.suite.tests[0].replay_status == "not_run"
    assert not other.hits and site.hits == ["/regression/buggy/mobile.html"]


@pytest.mark.anyio
async def test_passive_graph_does_not_visit_links(sites):
    site, other = sites
    path = "/regression/buggy/index.html"
    target = await Policy.from_env().approve(parse_url(site.origin + path))
    result = await inspect_root(target)
    assert [(n.depth, n.state, n.status_code) for n in result.graph.nodes] == [
        (0, "scanned", 200),
        (1, "discovered", None),
    ]
    assert result.graph.edges[0].target == site.origin + "/missing.html"
    assert site.hits == [path] and not other.hits
    assert result.suite is None and not result.findings


@pytest.mark.anyio
async def test_passive_inspection_captures_delayed_exception(sites):
    """The delayed validation fixture throws 2.5 seconds after navigation."""
    site, other = sites
    path = "/validation/async.html"
    target = await Policy.from_env().approve(parse_url(site.origin + path))
    async with asyncio.timeout(15):
        result = await inspect_root(target, generate_tests=True)
    assert result.page.status_code == 200
    assert result.page.javascript_errors == ["Late update failed"]
    assert [bug.category.value for bug in result.findings] == ["javascript_exception"]
    assert result.suite is not None and result.suite.generated == 0
    assert site.hits == [path] and not other.hits
