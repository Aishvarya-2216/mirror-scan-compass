"""Real Chromium traversals of the local website, including its failure cases."""

from collections import Counter

import pytest

from app.crawler import document_url, internal_links
from app.policy import Policy, parse_url

pytestmark = pytest.mark.anyio


async def crawl(client, url, **options):
    response = await client.post(
        "/api/v1/crawl", json={"url": url, "permission_confirmed": True, **options}
    )
    assert response.status_code == 200, response.text[:300]
    return response.json()


async def test_bfs_graph_shortest_paths_and_deduplication(sites, fixture_client):
    site, forbidden = sites
    root = site.origin + "/crawl/"
    guide, help_page, shared, missing, details = [
        root + name + ".html"
        for name in ("guide", "help", "shared", "missing", "details")
    ]
    result = await crawl(fixture_client, root + "#top", max_depth=3)
    order = [root, guide, help_page, shared, missing, details]
    assert result["start_url"] == root
    assert result["limits_reached"] == []
    assert [p["url"] for p in result["pages"]] == order
    assert all("screenshot_base64" not in p for p in result["pages"])
    assert result["pages"][0]["internal_links"] == [guide, help_page]
    assert result["pages"][2]["javascript_errors"] == ["Help menu failed"] * 2
    assert result["requests_used"] == len(site.hits) == 8
    assert [site.origin + hit for hit in site.hits if not hit.endswith(".png")] == order
    assert forbidden.hits == []

    graph = result["graph"]
    assert [node["url"] for node in graph["nodes"]] == order
    assert [node["depth"] for node in graph["nodes"]] == [0, 1, 1, 2, 2, 3]
    assert [node["status_code"] for node in graph["nodes"]] == [
        200,
        200,
        200,
        200,
        404,
        200,
    ]
    assert all(node["state"] == "scanned" for node in graph["nodes"])
    assert [(edge["source"], edge["target"]) for edge in graph["edges"]] == [
        (root, guide),
        (root, help_page),
        (guide, root),
        (guide, shared),
        (guide, missing),
        (help_page, shared),
        (help_page, missing),
        (shared, guide),
        (shared, details),
        (details, help_page),
    ]

    # Two parents link to the 404. Two pages request the same missing image.
    # Both issues keep the first shortest path. Raw observations retain repeats.
    assert [
        (issue["kind"], issue["url"], issue["status_code"], issue["path"])
        for issue in result["findings"]
    ] == [
        ("http_error", root + "missing.png", 404, [root, guide]),
        ("javascript_error", help_page, None, [root, help_page]),
        ("broken_link", missing, 404, [root, guide, missing]),
        ("javascript_error", details, None, [root, guide, shared, details]),
    ]


@pytest.mark.parametrize(
    ("options", "count", "limit"),
    [
        ({"max_depth": 0}, 1, "max_depth"),
        ({"max_depth": 1}, 3, "max_depth"),
        ({}, 5, "max_depth"),
        ({"max_pages": 1}, 1, "max_pages"),
        ({"max_pages": 2}, 2, "max_pages"),
        ({"max_pages": 4, "max_depth": 4}, 4, "max_pages"),
    ],
)
async def test_frontier_is_visible_but_never_requested(
    sites, fixture_client, options, count, limit
):
    site, _ = sites
    result = await crawl(fixture_client, site.origin + "/crawl/", **options)
    assert result["limits_reached"] == [limit]
    assert len(result["pages"]) == count
    nodes = result["graph"]["nodes"]
    assert len(nodes) > count
    assert all(n["state"] == "scanned" for n in nodes[:count])
    for node in nodes[count:]:
        assert node["state"] == "discovered"
        assert node["status_code"] is None
        assert node["url"] not in [site.origin + path for path in site.hits]
        assert all(issue["url"] != node["url"] for issue in result["findings"])


async def test_child_navigation_and_subrequests_are_isolated(sites, fixture_client):
    site, forbidden = sites
    root = site.origin + "/boundaries"
    result = await crawl(fixture_client, root)
    assert forbidden.hits == []
    assert Counter(site.hits) == Counter(
        [
            "/boundaries",
            "/redirect",
            "/disconnect",
            "/unavailable",
            "/requests",
            "/isolated",
            "/redirect",
            "/disconnect",
        ]
    )
    assert all(n["url"].startswith(site.origin + "/") for n in result["graph"]["nodes"])
    assert [n["state"] for n in result["graph"]["nodes"]] == [
        "scanned",
        "blocked",
        "failed",
        "scanned",
        "scanned",
        "scanned",
    ]
    assert result["pages"][-1]["title"] == "Fresh"
    issues = result["findings"]
    assert [i["kind"] for i in issues[:3]] == [
        "blocked_request",
        "network_error",
        "http_error",
    ]
    assert issues[2]["status_code"] == 503
    assert issues[2]["path"] == [root, site.origin + "/unavailable"]
    assert any(
        i["url"] == forbidden.origin + "/image"
        and i["kind"] == "blocked_request"
        and i["path"] == [root, site.origin + "/requests"]
        for i in issues
    )


async def test_failed_navigations_count_towards_page_cap(sites, fixture_client):
    site, forbidden = sites
    result = await crawl(fixture_client, site.origin + "/boundaries", max_pages=3)
    assert site.hits == ["/boundaries", "/redirect", "/disconnect"]
    assert forbidden.hits == []
    assert result["limits_reached"] == ["max_pages"]
    assert len(result["pages"]) == 1


async def test_missing_start_page_is_an_http_error(sites, fixture_client):
    site, _ = sites
    url = site.origin + "/crawl/missing.html"
    result = await crawl(fixture_client, url)
    assert result["pages"][0]["status_code"] == 404
    assert result["graph"]["edges"] == []
    assert result["findings"] == [
        {
            "kind": "http_error",
            "url": url,
            "message": "HTTP 404",
            "status_code": 404,
            "path": [url],
        }
    ]


async def test_document_identity_and_server_side_link_filter(sites):
    site, forbidden = sites
    target = await Policy.from_env().approve(parse_url(site.origin))
    assert document_url(target.url) == site.origin + "/"
    assert internal_links(
        target,
        [
            site.origin + "/a/../page?q=1#top",
            site.origin + "/page?q=1#footer",
            site.origin + "/page?q=2",
            site.origin + "/encoded%2Fpath",
            forbidden.origin + "/other",
            site.origin.replace("http://", "https://"),
            site.origin.replace("http://", "http://user@"),
            "file:///local",
            "javascript:void(0)",
        ],
    ) == [
        site.origin + "/page?q=1",
        site.origin + "/page?q=2",
        site.origin + "/encoded%2Fpath",
    ]
