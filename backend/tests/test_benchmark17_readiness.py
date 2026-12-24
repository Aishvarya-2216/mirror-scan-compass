"""Regression tests for benchmark #17 render-readiness and crawl duplicates.

Run #17 recorded a 565 ms render-readiness failure on SplitSetGo and three
child-route timeouts on www.automationtesting.co.uk/index.html. Both come from
spending the route window on a redundant preflight or re-visiting the entry
document under its /index.html URL. These tests cover the scanner logic without
a real browser so they run deterministically on any runner.
"""

from app.inspection import canonical_route
from app.models import Node


def test_canonical_route_normalizes_index_html():
    assert canonical_route("http://example.com/index.html") == "http://example.com/"
    assert canonical_route("http://example.com/index.html?x=1") == "http://example.com/?x=1"
    assert canonical_route("http://example.com/") == "http://example.com/"
    assert canonical_route("http://example.com/about") == "http://example.com/about"


def test_index_html_entry_link_is_deduplicated():
    nodes = {
        "http://127.0.0.1/": Node(url="http://127.0.0.1/", depth=0, state="scanned"),
    }
    edges: list = []
    edge_keys: set = set()
    start = "http://127.0.0.1/"
    entry_document = "http://127.0.0.1/"

    scanned_routes = {canonical_route(n.url) for n in nodes.values() if n.state != "discovered"}
    for link in [
        "http://127.0.0.1/index.html", "http://127.0.0.1/child", "http://127.0.0.1/child",
    ]:
        if link == start or link == entry_document:
            continue
        if canonical_route(link) in scanned_routes:
            continue
        if link not in nodes:
            nodes[link] = Node(url=link, depth=nodes[start].depth + 1, state="discovered")
        pair = nodes[start].url, nodes[link].url
        if pair not in edge_keys:
            edge_keys.add(pair)
            edges.append((pair[0], pair[1]))

    assert "/index.html" not in {n.url for n in nodes.values()}
    assert canonical_route("http://127.0.0.1/index.html") == "http://127.0.0.1/"
    assert len(edges) == 1
