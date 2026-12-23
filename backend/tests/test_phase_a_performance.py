"""Regression tests for Phase A performance root causes.

These guards pin the behavioural constants introduced during Phase A so a
future refactor cannot silently reintroduce the eliminated bottlenecks:

* ``LINKS_SCRIPT`` must stop iterating every link element at a bounded cap
  so the discovery script does not rescan thousands of identical links on
  dense pages (excessive DOM traversal).
* ``MAX_CONNECTIONS`` must stay above the previous value so concurrent
  dependency fetches are not serialized behind an undersized pool
  (proxy/connection saturation).
* The compositor screencast frame must time out quickly and fall back to
  ``Page.captureScreenshot`` instead of blocking up to ~1.25s per
  screenshot (excessive screenshot capture overhead).
"""

from __future__ import annotations

import inspect

import pytest

from app.network import MAX_CONNECTIONS
from app import scanner


def test_links_script_caps_link_iteration():
    """Link discovery script must not walk thousands of link elements."""
    assert "Math.min(document.links.length, 1024)" in scanner.LINKS_SCRIPT


def test_connection_pool_not_saturated():
    """The dependency client must keep more than one concurrent connection."""
    assert MAX_CONNECTIONS == 12


def test_screencast_timeout_falls_back_quickly():
    """Compositor frame capture must time out well below one second."""
    source = inspect.getsource(scanner.capture_compositor_frame)
    assert "asyncio.timeout(0.5)" in source
