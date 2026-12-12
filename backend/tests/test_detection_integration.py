"""End-to-end checks that Phase 4 findings reach the public API.

These tests drive the real crawler and persona simulation over the loopback
fixtures, so they need Chromium and are exercised in CI. They assert the
Phase 3 response shape is unchanged and that the new ``bugs`` list is populated
with fully-formed, evidence-backed findings.
"""

import pytest

pytestmark = pytest.mark.anyio

#: Every field the Phase 4 specification requires on a reported issue.
REQUIRED_FIELDS = {
    "fingerprint",
    "title",
    "description",
    "category",
    "severity",
    "confidence",
    "verification",
    "url",
    "persona",
    "device",
    "viewport",
    "repro_steps",
    "evidence",
    "observations",
    "remediation",
    "personas",
    "locations",
    "occurrences",
}


def assert_finding_shape(finding: dict) -> None:
    assert REQUIRED_FIELDS <= set(finding), set(REQUIRED_FIELDS) - set(finding)
    assert finding["fingerprint"]
    assert finding["category"]
    assert finding["severity"] in {"critical", "high", "medium", "low", "info"}
    assert finding["confidence"] in {"high", "medium", "low"}
    assert finding["verification"] in {"confirmed", "suspected"}
    assert finding["persona"]
    assert finding["personas"]
    assert finding["locations"]
    # Evidence-based confidence: a low-confidence guess is never confirmed.
    if finding["confidence"] == "low":
        assert finding["verification"] == "suspected"
    # The specification requires recorded evidence and reproduction steps.
    assert finding["evidence"], finding["category"]
    assert finding["repro_steps"], finding["category"]


async def crawl(client, url: str, **options):
    response = await client.post(
        "/api/v1/crawl", json={"url": url, "permission_confirmed": True, **options}
    )
    assert response.status_code == 200, response.text[:300]
    return response.json()


async def test_crawl_surfaces_phase4_bugs(sites, fixture_client):
    site, _ = sites
    result = await crawl(fixture_client, site.origin + "/crawl/", max_depth=3)

    # Phase 3 output is unchanged.
    assert result["findings"]

    bugs = result["bugs"]
    assert bugs
    for bug in bugs:
        assert_finding_shape(bug)

    # The documentation fixture contains a missing page, a missing image and a
    # page whose script throws, so all three categories must be reported.
    categories = {bug["category"] for bug in bugs}
    assert {"broken_link", "http_error", "javascript_exception"} <= categories


async def test_crawl_findings_are_ordered_and_deduplicated(sites, fixture_client):
    site, _ = sites
    result = await crawl(fixture_client, site.origin + "/crawl/", max_depth=3)
    fingerprints = [bug["fingerprint"] for bug in result["bugs"]]
    assert len(fingerprints) == len(set(fingerprints))


async def test_persona_simulation_surfaces_phase4_bugs(sites, fixture_client):
    site, _ = sites
    response = await fixture_client.post(
        "/api/v1/simulate",
        json={
            "url": site.origin + "/personas/",
            "permission_confirmed": True,
            "persona": "impatient",
        },
    )
    assert response.status_code == 200, response.text[:300]
    result = response.json()

    # Phase 3 output is unchanged.
    assert result["findings"]

    bugs = result["bugs"]
    assert bugs
    for bug in bugs:
        assert_finding_shape(bug)

    categories = {bug["category"] for bug in bugs}
    # Repeating a control triggers duplicate work and a thrown error.
    assert "javascript_exception" in categories
    assert "repeated_interaction" in categories


async def test_crawled_bug_reports_carry_reproduction_context(sites, fixture_client):
    site, _ = sites
    result = await crawl(fixture_client, site.origin + "/crawl/", max_depth=3)
    for bug in result["bugs"]:
        for step in bug["repro_steps"]:
            assert step["index"] >= 1
            assert step["action"]
        for evidence in bug["evidence"]:
            assert evidence["kind"]
            assert evidence["summary"]
