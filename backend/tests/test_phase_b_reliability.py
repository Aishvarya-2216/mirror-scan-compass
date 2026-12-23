"""Regression tests for Phase B core scanner reliability root causes.

These guards pin the behavioural constants introduced during Phase B so a
future refactor cannot silently reintroduce the reliability regressions:

* The browser context creation stage must allow enough time for Chromium to
  initialise on slow hosts so dynamic rendering, crawling and accessibility
  audits can complete within the scan budget.
* Operator session files must fail closed on platforms that cannot enforce
  the required symlink-following and owner-only permission guarantees
  (covered in tests/test_browser_state.py).
"""

from __future__ import annotations

import inspect

import pytest

from app import scanner


def test_browser_context_stage_allows_slow_chromium_initialisation():
    """Browser context creation must not time out before Chromium is ready.

    The previous 3s limit aborted every scan on hosts where Chromium context
    creation exceeds it (e.g. Windows). The limit must stay generous enough
    that dynamic rendering, crawling and accessibility audits can proceed.
    """
    source = inspect.getsource(scanner.open_page)
    assert "browser_context" in source
    assert "limit=5" in source
