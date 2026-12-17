"""Observe SPA readiness within the scan deadline using only browser evidence."""

import asyncio
from time import monotonic
from typing import Literal

from playwright.async_api import Page
from pydantic import BaseModel

from .network import Network

POLL_SECONDS = 0.15
QUIET_SECONDS = 0.45
ENTRY_WINDOW_MS = 4_500
MAX_RENDER_WINDOW_MS = 30_000
LINK_WINDOW_MS = 1_000

READINESS_SCRIPT = r"""
() => {
    const body = document.body;
    const visible = element => {
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 &&
            getComputedStyle(element).visibility === 'visible' &&
            getComputedStyle(element).opacity !== '0';
    };
    const text = body?.innerText.trim() ?? '';
    const onlyLoading = /^(loading|please wait|initiali[sz]ing|starting)(?:\s+(?:your\s+)?(?:app|dashboard|workspace|session))?[\s.…!]*$/i.test(text);
    const loadingStatus = /^(loading\b|please wait\b|signing in\b|checking (?:your )?session\b)/i;
    const marker = [...document.querySelectorAll(
        '[aria-busy="true"], progress:not([value]), [role="progressbar"]:not([aria-valuenow]), .loading, ' +
        '.loading-screen, .spinner, [data-loading="true"], [role="status"]'
    )].slice(0, 64).some(element => visible(element) &&
        (element.getAttribute('role') !== 'status' || loadingStatus.test(element.textContent.trim())));
    const visibleMedia = [...document.querySelectorAll('img, video, canvas, svg')]
        .slice(0, 64).filter(element => visible(element) &&
            (!element.matches('img') || element.naturalWidth > 0)).length;
    const navigation = performance.getEntriesByType('navigation')[0];
    return {
        loading: onlyLoading || marker,
        content: (!onlyLoading && Boolean(text)) || visibleMedia > 0,
        parsing: document.readyState === 'loading',
        fontsPending: document.fonts.status === 'loading',
        signature: [text.length, text.slice(0, 256), text.slice(-256), visibleMedia],
        loadEvent: navigation?.loadEventEnd > 0 ? Math.round(navigation.loadEventEnd) : null,
        domContentLoaded: navigation?.domContentLoadedEventEnd > 0
            ? Math.round(navigation.domContentLoadedEventEnd) : null,
        firstContentfulPaint: Math.round(performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0) || null
    };
}
"""


class Rendering(BaseModel):
    status: Literal["settled", "partial", "incomplete"]
    waited_ms: int
    timed_out: bool = False
    quiet_ms: int | None = None
    dom_content_loaded_ms: int | None = None
    first_contentful_paint_ms: int | None = None
    load_event_ms: int | None
    reasons: list[str]


async def observe_rendering(page: Page, network: Network, window_ms: int) -> Rendering:
    started = monotonic()
    deadline = started + window_ms / 1000
    stable_since: float | None = None
    sample = {
        "loading": False, "content": False, "parsing": True, "fontsPending": False,
        "signature": None, "loadEvent": None, "domContentLoaded": None, "firstContentfulPaint": None,
    }
    quiet_ms = None
    try:
        async with asyncio.timeout_at(asyncio.get_running_loop().time() + window_ms / 1000):
            while True:
                previous_signature = sample["signature"]
                sample = await page.evaluate(READINESS_SCRIPT)
                now = monotonic()
                if (
                    sample["content"] and not sample["loading"] and not sample["parsing"]
                    and not sample["fontsPending"] and not network.in_flight
                ):
                    if stable_since is None or previous_signature != sample["signature"]:
                        stable_since = now
                    quiet = now - max(stable_since, network.last_activity)
                    # Allow the app to begin hydration before accepting a quiet window.
                    if quiet >= QUIET_SECONDS and (now - started) >= min(window_ms / 2000, 1.05):
                        quiet_ms = round(quiet * 1000)
                        break
                else:
                    stable_since = None
                await asyncio.sleep(min(POLL_SECONDS, max(0, deadline - now)))
    except TimeoutError:
        pass

    reasons = []
    if sample["loading"]:
        reasons.append("A loading indicator was still visible when the observation window ended.")
    if not sample["content"]:
        reasons.append("The page showed no visible content beyond its loading state.")
    if sample["parsing"]:
        reasons.append("The document was still being parsed at capture.")
    if sample["fontsPending"]:
        reasons.append("Web fonts were still loading at capture.")
    if network.in_flight:
        reasons.append("Resource requests were still active at capture.")
    if quiet_ms is None and not reasons:
        reasons.append("The page did not reach a quiet render window before capture.")
    if sample["loadEvent"] is None:
        reasons.append("The browser load event had not completed by the readiness check.")
    return Rendering(
        status="incomplete" if quiet_ms is None else "partial" if reasons else "settled",
        timed_out=quiet_ms is None,
        quiet_ms=quiet_ms,
        waited_ms=round((monotonic() - started) * 1000),
        load_event_ms=sample["loadEvent"],
        dom_content_loaded_ms=sample["domContentLoaded"],
        first_contentful_paint_ms=sample["firstContentfulPaint"],
        reasons=reasons,
    )
