"""Regression coverage for capture_signals on heavy, homepage-like DOMs.

The scanner's own demo homepage runs GSAP/ScrollTrigger, SplitText and a
Three.js canvas, which produces a large interactive DOM. The old capture script
evaluated ``innerText`` twice per control and walked every matching node
unboundedly; the optimized script reads text once, reuses it for the accessible
name, bounds the busy query and caps the inspected node count. These tests pin
down that evidence (names, text, disabled state, no private-value leakage) is
preserved and that a heavy page still yields a complete signal set.
"""

import time
from contextlib import asynccontextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from app.demo.api import _approve
from app.detection.signals import capture_signals
from app.network import Budget
from app.scanner import browser_session, observe, open_page

pytestmark = pytest.mark.anyio

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixture"


@asynccontextmanager
async def _origin():
    handler = lambda *a, **k: SimpleHTTPRequestHandler(*a, directory=str(FIXTURE_ROOT), **k)  # noqa: E731
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


async def test_capture_signals_on_heavy_dom_preserves_evidence_and_completes():
    async with _origin() as origin:
        target = await _approve(origin, "/heavy.html")
        async with (
            browser_session(target) as browser,
            open_page(browser, target, Budget()) as (page, net),
        ):
            observed = await observe(page, net, crawl=True)
            assert observed is not None
            started = time.monotonic()
            signals = await capture_signals(page, observed)
            elapsed = time.monotonic() - started
            assert signals is not None
            # The heavy fixture defines exactly 111 interactive controls (100 links,
            # 5 inputs, 4 buttons, 1 select, 1 textarea); every one must be captured
            # (under MAX_ELEMENTS=200 and maxInspected=1500) with none dropped.
            assert len(signals.elements) == 111
            by_name = {e.accessible_name: e for e in signals.elements}
            # Accessible-name precedence still works with the precomputed text.
            assert by_name["Link one"].text == "Link one"
            assert by_name["Four labelled link"].accessible_name == "Four labelled link"  # aria-label wins
            assert by_name["Five"].accessible_name == "Five"  # visible text beats title (accname)
            # Disabled state is preserved.
            assert by_name["Disabled action"].disabled is True
            # Private input values never leak into the accessible name/text.
            assert (
                "private" not in (by_name.get("Password placeholder") or signals.elements[0]).accessible_name.lower()
            )
            # The capture completes within a generous bound on the heavy DOM.
            assert elapsed < 10, f"capture_signals took {elapsed:.1f}s on heavy DOM"