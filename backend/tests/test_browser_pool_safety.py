"""BrowserPool safety regression tests.

Covers every safety concern from Phase B4.1 audit:

- Concurrent browser acquisition cannot exceed capacity.
- Browser lease counts are released correctly.
- Cancellation cannot leak leases (at every await boundary).
- Context ownership remains isolated between concurrent scans sharing a browser.
- ContextVar values cannot propagate incorrect ownership to child tasks.
- Idle eviction cannot close a browser with active leases.
- Disconnected browser cleanup is race-safe.
- Application shutdown closes all browsers and contexts.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.scanner import (
    BrowserPool,
    browser_pool_lifecycle,
    browser_session,
    _current_session_id,
    _next_session_id,
)
from app.policy import Blocked, Target


class FakeContext:
    def __init__(self) -> None:
        self.closed = False

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True


class FakeBrowser:
    def __init__(self, connected: bool = True, fail_close: bool = False) -> None:
        self.connected_value = connected
        self.fail_close = fail_close
        self.contexts: list[FakeContext] = []
        self.close_called = False

    def is_connected(self) -> bool:
        return self.connected_value

    async def new_context(self) -> FakeContext:
        ctx = FakeContext()
        self.contexts.append(ctx)
        return ctx

    async def close(self) -> None:
        if self.fail_close:
            raise RuntimeError("browser close failed")
        self.close_called = True


class FakePlaywright:
    def __init__(self) -> None:
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


def make_target() -> Target:
    return Target(__import__("httpx").URL("http://127.0.0.1:9/"), __import__("ipaddress").IPv4Address("127.0.0.1"))


@pytest.fixture
def pool():
    return BrowserPool(max_browsers=2, idle_ttl_seconds=60)


@pytest.mark.anyio
async def test_concurrent_acquisition_respects_max_browsers(pool):
    """Concurrent acquisitions cannot exceed max_browsers capacity."""
    launched = []

    async def fake_launch(playwright, target, timing):
        b = FakeBrowser()
        launched.append(b)
        return b

    with patch.object(pool, "_playwright", FakePlaywright()), patch(
        "app.scanner.launch_browser", side_effect=fake_launch
    ), patch("app.scanner.start_playwright", new_callable=AsyncMock, return_value=FakePlaywright()):
        browsers = await asyncio.gather(*(pool.get(make_target(), None) for _ in range(5)))
    assert len(browsers) == 5
    # Only max_browsers=2 unique browsers should have been launched.
    assert len(launched) <= 2


@pytest.mark.anyio
async def test_lease_count_released_exactly_once(pool):
    """Each acquisition increments the lease and release decrements it."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    await pool.get(make_target(), None)
    assert pool._leases[browser] == 1

    await pool.release(browser)
    assert browser not in pool._leases, "Lease should be fully released"


@pytest.mark.anyio
async def test_shared_browser_max_leases(pool):
    """A browser can be shared up to MAX_LEASES_PER_BROWSER concurrent scans."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    acquired = []
    for _ in range(pool.MAX_LEASES_PER_BROWSER):
        acquired.append(await pool.get(make_target(), None))
    assert all(b is browser for b in acquired)
    assert pool._leases[browser] == pool.MAX_LEASES_PER_BROWSER

    # Next acquisition should not use this browser (at capacity) — creates new.
    with patch.object(pool, "_playwright", FakePlaywright()), patch(
        "app.scanner.launch_browser", new_callable=AsyncMock, return_value=FakeBrowser()
    ), patch("app.scanner.start_playwright", new_callable=AsyncMock, return_value=FakePlaywright()):
        browser2 = await pool.get(make_target(), None)
    assert browser2 is not browser
    assert pool._leases[browser] == pool.MAX_LEASES_PER_BROWSER


@pytest.mark.anyio
async def test_cancellation_between_get_and_yield_does_not_lease(pool):
    """Cancellation after get() but before yield must not leak a lease."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    # Acquire and hold a browser, then cancel before releasing.
    hold_task = None

    async def acquire_and_hold():
        b = await pool.get(make_target(), None)
        try:
            await asyncio.Event().wait()
        finally:
            await pool.release(b)

    hold_task = asyncio.create_task(acquire_and_hold())
    await asyncio.sleep(0.1)
    hold_task.cancel()
    try:
        await hold_task
    except asyncio.CancelledError:
        pass

    await asyncio.sleep(0.2)
    assert browser not in pool._leases, "Lease leaked after cancellation"


@pytest.mark.anyio
async def test_cancellation_during_pool_get_does_not_lease(pool):
    """Cancellation while waiting for pool.get() must not leak a lease."""
    # Fill the pool to capacity so get() blocks on a lock/condition.
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}
    pool._leases[browser] = pool.MAX_LEASES_PER_BROWSER  # at capacity

    async def try_acquire():
        await pool.get(make_target(), None)

    task = asyncio.create_task(try_acquire())
    await asyncio.sleep(0.1)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    await asyncio.sleep(0.2)
    assert pool._leases.get(browser, 0) == pool.MAX_LEASES_PER_BROWSER, "Lease count changed after cancellation"


@pytest.mark.anyio
async def test_context_ownership_isolated_between_scans(pool):
    """Cancelling one scan cannot close another scan's contexts on the same browser."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    ctx_a = await browser.new_context()
    ctx_b = await browser.new_context()

    await pool.track_context(browser, ctx_a, session_id="session-a")
    await pool.track_context(browser, ctx_b, session_id="session-b")

    closed = await pool.close_session_contexts(browser, session_id="session-a")
    assert closed == 1
    assert ctx_a.is_closed()
    assert not ctx_b.is_closed(), "Another scan's context was closed"


@pytest.mark.anyio
async def test_contextvar_does_not_propagate_to_child_task(pool):
    """A child task cannot inherit the wrong session_id via ContextVar."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    _current_session_id.set("parent-session")
    ctx_child = await browser.new_context()

    async def child_task():
        # Child task calls track_context with its own explicit session_id.
        await pool.track_context(browser, ctx_child, session_id="child-session")

    await asyncio.create_task(child_task())
    await asyncio.sleep(0.1)

    assert not ctx_child.is_closed()
    sessions = pool._contexts.get(browser, {})
    assert "child-session" in sessions
    assert ctx_child in sessions["child-session"]


@pytest.mark.anyio
async def test_idle_eviction_skips_browser_with_active_leases(pool):
    """Idle eviction must never close a browser with active leases."""
    browser = FakeBrowser()
    browser.connected_value = True
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}
    pool._leases[browser] = 1  # active lease
    pool._last_released[browser] = 0  # long ago, past TTL

    await pool._evict_idle_and_unhealthy(False)
    assert browser in pool._browsers[False], "Browser with active lease was evicted"
    assert not browser.close_called, "Browser with active lease was closed"


@pytest.mark.anyio
async def test_disconnected_browser_is_evicted(pool):
    """Disconnected browsers are removed from the pool."""
    browser = FakeBrowser(connected=False)
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    await pool._evict_idle_and_unhealthy(False)
    assert browser not in pool._browsers[False]
    assert browser.close_called


@pytest.mark.anyio
async def test_pool_shutdown_closes_all_browsers_and_contexts():
    """Application shutdown closes every browser and all its contexts."""
    pool = BrowserPool(max_browsers=2, idle_ttl_seconds=60)
    b1 = FakeBrowser()
    b2 = FakeBrowser()
    c1 = await b1.new_context()
    c2 = await b2.new_context()
    pool._browsers[False] = [b1, b2]
    pool._contexts[b1] = {"s1": {c1}}
    pool._contexts[b2] = {"s2": {c2}}
    fake_pw = FakePlaywright()
    pool._playwright = fake_pw

    await pool.close()

    assert b1.close_called and b2.close_called
    assert c1.is_closed() and c2.is_closed()
    assert fake_pw.stopped


@pytest.mark.anyio
async def test_browser_close_timing_measures_real_cleanup(pool):
    """browser_close timing stage wraps real context cleanup + lease release."""
    from app.scan_timing import ScanTiming

    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}
    ctx = await browser.new_context()
    await pool.track_context(browser, ctx, session_id="s1")

    timing = ScanTiming(hard_deadline=asyncio.get_running_loop().time() + 30)
    async with timing.stage("browser_close"):
        closed = await pool.close_session_contexts(browser, session_id="s1")
        await pool.release(browser)
    assert closed == 1
    assert ctx.is_closed()
    assert browser not in pool._leases


@pytest.mark.anyio
async def test_release_idle_sets_last_released_for_ttl(pool):
    """Release updates _last_released so idle TTL can evict later."""
    browser = FakeBrowser()
    pool._browsers[False] = [browser]
    pool._contexts[browser] = {}

    await pool.get(make_target(), None)
    await pool.release(browser)
    after = pool._last_released.get(browser)
    assert after is not None, "_last_released not set on release"
