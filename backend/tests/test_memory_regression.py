"""Memory regression: repeated controlled scans must not leak RSS.

Runs N sequential scans against the local fixture and asserts process RSS
growth stays bounded, catching retained browser contexts, DOM buffers and
network buffers across scans.
"""

import gc

import pytest

pytestmark = pytest.mark.anyio

try:  # pragma: no cover - platform dependent
    import psutil  # type: ignore

    def _rss_mb() -> int:
        return psutil.Process().memory_info().rss // (1024 * 1024)

except Exception:  # pragma: no cover
    pytest.importorskip("resource")

    def _rss_mb() -> int:  # type: ignore
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


async def _scan(api, url: str) -> dict:
    response = await api.post("/api/v1/scan", json={"url": url, "permission_confirmed": True})
    assert response.status_code == 200, response.text[:300]
    return response.json()


@pytest.mark.parametrize("iterations", [5])
async def test_repeated_scans_do_not_grow_memory(sites, fixture_client, iterations: int):
    approved, forbidden = sites
    origin = approved.origin
    assert forbidden.hits == []
    _scan(fixture_client, origin + "/")
    gc.collect()
    baseline = _rss_mb()
    for _ in range(iterations):
        result = await _scan(fixture_client, origin + "/")
        assert result["status_code"] == 200
        assert result["screenshot_base64"]
    gc.collect()
    growth_mb = _rss_mb() - baseline
    # Generous ceiling: several full scans should not add more than 250 MiB.
    # A leak of contexts/buffers would exceed this; benign allocator growth
    # and cache warm-up are accounted for.
    assert growth_mb < 250, f"RSS grew {growth_mb} MiB over {iterations} scans"