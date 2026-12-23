"""Observe SPA readiness within the scan deadline using only browser evidence."""

import asyncio
from time import monotonic
from typing import Literal, TypedDict

from playwright.async_api import Page
from pydantic import BaseModel, Field

from .network import Network, ResourceEvidence

POLL_SECONDS = 0.15
QUIET_SECONDS = 0.45
AUTH_BLOCKED_GRACE_SECONDS = 0.9
ENTRY_WINDOW_MS = 4_500
MAX_RENDER_WINDOW_MS = 30_000
LINK_WINDOW_MS = 1_000
REGRESSION_OBSERVATION_MS = 2_800

READINESS_SCRIPT = r"""
() => {
    const body = document.body;
    const visible = element => {
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 &&
            rect.bottom > 0 && rect.right > 0 &&
            rect.top < window.innerHeight && rect.left < window.innerWidth &&
            element.checkVisibility({opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true});
    };
    const surface = document.querySelector('main, [role="main"]');
    const text = (surface || body)?.innerText.trim() ?? '';
    const startupText = /^(loading|please wait|initiali[sz]ing|starting|preparing|checking (?:your )?session)(?:\s+(?:(?:the|your)\s+)?(?:app(?:lication)?|dashboard|workspace|session))?[\s.…!]*$/i;
    const startupMessage = /^(?:(?:loading|initiali[sz]ing|starting|preparing)(?:\s+[\p{L}\p{N}_-]+){0,4}|finali[sz]ing setup)[\s.:]*(?:\.{2,}|…)$/iu;
    const lines = text.length <= 180 ? text.split(/\n+/).map(value => value.trim()).filter(Boolean) : [];
    const loadingProgress = lines.some(value => /^(?:100|\d{1,2})\s*%$/.test(value)) &&
        lines.some(value => !startupText.test(value) && /[\p{L}][\s\p{L}\p{N}-]*(?:\.{2,}|…)$/u.test(value));
    const onlyLoading = startupText.test(text) || (
        lines.length > 0 && lines.length <= 5 && (loadingProgress || lines.some(value => startupMessage.test(value))) &&
        ![...((surface || body)?.querySelectorAll('a[href], button, input, select, textarea') || [])]
            .slice(0, 24).some(visible)
    );
    // Focus readiness on rendered application content. Navigation text can
    // appear before the main surface hydrates.
    const contentRoot = surface || body;
    const pageChrome = 'nav, [role="navigation"], [role="banner"], [role="contentinfo"]' +
        (surface ? '' : ', header, footer');
    const decoration = pageChrome + ', [aria-hidden="true"], [aria-busy="true"], .spinner, [role="status"]';
    const visibleCopy = [...(contentRoot?.querySelectorAll(
        'h1, h2, h3, p, li, td, button, label, figcaption, [role="heading"]'
    ) || [])].slice(0, 40).filter(element => visible(element) &&
        !element.closest(decoration))
        .map(element => (element.innerText || '').trim())
        .filter(value => value && !startupText.test(value)).slice(0, 12).join(' ').slice(0, 512);
    const directCopy = Array.from(contentRoot?.childNodes || [])
        .filter(node => node.nodeType === Node.TEXT_NODE)
        .map(node => node.textContent.trim()).join(' ').slice(0, 512);
    const chromeIsPresent = !surface && Boolean(body?.querySelector(pageChrome));
    const contentCopy = visibleCopy || directCopy || (!surface && !chromeIsPresent ? text.slice(0, 512) : '');
    const hasText = Boolean(contentCopy && !startupText.test(contentCopy) && (!surface || visible(surface)));
    const loadingStatus = /^(loading\b|please wait\b|signing in\b|checking (?:your )?session\b)/i;
    const marker = [...document.querySelectorAll(
        '[aria-busy="true"], progress:not([value]), [role="progressbar"]:not([aria-valuenow]), .loading, ' +
        '.loading-screen, .splash-screen, .spinner, [data-loading="true"], [data-skeleton], ' +
        '[data-state="loading"], [role="status"]'
    )].slice(0, 64).some(element => visible(element) &&
        (element.getAttribute('role') !== 'status' || loadingStatus.test(element.textContent.trim())));
    const visibleMedia = [...(contentRoot?.querySelectorAll('img, video, canvas, svg') || [])]
        .slice(0, 64).filter(element => visible(element) && !element.closest(decoration) &&
            (!element.matches('svg, canvas') || (
                (element.getAttribute('aria-label') || element.getAttribute('aria-labelledby') || element.querySelector('title')) &&
                element.getBoundingClientRect().width >= 32 && element.getBoundingClientRect().height >= 32
            )) &&
            (!element.matches('img') || element.naturalWidth > 0) &&
            (!element.matches('video') || (element.readyState >= 2 &&
                Boolean(element.getAttribute('aria-label') || element.getAttribute('aria-labelledby') || element.controls))) &&
            !element.closest('[aria-busy="true"], .spinner, [role="progressbar"], [role="status"]')).length;
    const largeAnimatedSurface = [...document.querySelectorAll('canvas, video')].slice(0, 24)
        .some(element => {
            if (!visible(element)) return false;
            const rect = element.getBoundingClientRect();
            return rect.width * rect.height >= innerWidth * innerHeight * .12;
        });
    const challenge = /^[\s]*(verify (that )?you are human|checking your browser|human verification)\b/i
        .test(document.title) || [...document.querySelectorAll('[role="dialog"], main h1, main h2, body > h1')]
            .slice(0, 32).some(element => visible(element) &&
                /verify (that )?you are human|complete (the )?captcha/i.test(element.textContent));
    const signInHeading = [...document.querySelectorAll('h1, h2, [role="heading"]')].slice(0, 32)
        .some(element => visible(element) && /^(sign[ -]?in|log[ -]?in|authentication required)(?:\s|$)/i
            .test(element.textContent.trim()));
    const authPrompt = !marker && signInHeading && (
        [...document.querySelectorAll('input[type="password"]')].slice(0, 16).some(visible) ||
        /(?:sign[ -]?in|log[ -]?in) to (?:continue|access)|authentication required/i.test(text)
    );
    const navigation = performance.getEntriesByType('navigation')[0];
    return {
        loading: onlyLoading || marker,
        title: document.title.slice(0, 512),
        access_challenge: challenge,
        authentication_required: authPrompt,
        executable_scripts: Array.from(document.scripts).slice(0, 64).some(script =>
            !script.type || script.type === "module" || /^(?:text|application)\/(?:java|ecma)script$/i.test(script.type)),
        content: hasText || visibleMedia > 0,
        content_kind: hasText ? "visible_text" : visibleMedia > 0 ? "visible_media" : "none",
        large_animated_surface: largeAnimatedSurface,
        parsing: document.readyState === 'loading',
        fontsPending: document.fonts.status === 'loading',
        signature: [contentCopy.length, contentCopy.slice(0, 256), contentCopy.slice(-256), visibleMedia],
        loadEvent: navigation?.loadEventEnd > 0 ? Math.round(navigation.loadEventEnd) : null,
        domContentLoaded: navigation?.domContentLoadedEventEnd > 0
            ? Math.round(navigation.domContentLoadedEventEnd) : null,
        firstContentfulPaint: Math.round(performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0) || null
    };
}
"""


class ReadinessSample(TypedDict):
    loading: bool
    content: bool
    content_kind: Literal["visible_text", "visible_media", "none"]
    large_animated_surface: bool
    parsing: bool
    fontsPending: bool
    signature: list[int | str] | None
    loadEvent: int | None
    domContentLoaded: int | None
    firstContentfulPaint: int | None
    access_challenge: bool
    authentication_required: bool
    title: str
    executable_scripts: bool


class Rendering(BaseModel):
    status: Literal["settled", "partial", "incomplete"]
    waited_ms: int
    timed_out: bool = False
    access_challenge: bool = False
    disposition: Literal["rendered", "authentication_required", "policy_restricted", "incomplete"] = "incomplete"
    content_visible: bool = False
    content_kind: Literal["visible_text", "visible_media", "none"] = "none"
    large_animated_surface: bool = False
    quiet_ms: int | None = None
    observed_busy_ms: int | None = None
    sampled_title: str = Field(default="", exclude=True)
    dom_content_loaded_ms: int | None = None
    first_contentful_paint_ms: int | None = None
    load_event_ms: int | None
    resource_evidence: list[ResourceEvidence] = Field(default_factory=list)
    reasons: list[str]


async def observe_rendering(
    page: Page, network: Network, window_ms: int, *, minimum_ms: int = 0, status_code: int = 200,
) -> Rendering:
    started = monotonic()
    deadline = started + window_ms / 1000
    stable_since: float | None = None
    blocked_stable_since: float | None = None
    auth_blocked_early_stop = False
    sample: ReadinessSample = {
        "loading": False, "content": False, "content_kind": "none", "large_animated_surface": False, "parsing": True, "fontsPending": False,
        "signature": None, "loadEvent": None, "domContentLoaded": None, "firstContentfulPaint": None,
        "access_challenge": False, "authentication_required": False, "title": "", "executable_scripts": False,
    }
    quiet_ms = None
    busy_since: float | None = None
    last_busy: float | None = None
    script_floor = min(REGRESSION_OBSERVATION_MS, max(0, window_ms - 750)) / 1000
    # Leave time for sampling and browser work after longer evidence observations.
    evidence_floor = min(minimum_ms, max(0, window_ms - 750))
    minimum_seconds = max(min(window_ms / 2000, 1.05), evidence_floor / 1000)
    try:
        async with asyncio.timeout_at(asyncio.get_running_loop().time() + window_ms / 1000):
            while True:
                previous_signature = sample["signature"]
                sample = await page.evaluate(READINESS_SCRIPT)
                now = monotonic()
                if sample["loading"]:
                    if last_busy is None or now - last_busy > 3 * POLL_SECONDS:
                        busy_since = now
                    last_busy = now
                else:
                    busy_since = last_busy = None
                if sample["access_challenge"] or sample.get("authentication_required"):
                    break
                # Stop waiting early when a required authentication bootstrap
                # (e.g. Clerk POST /v1/dev_browser) was definitively blocked by
                # policy and the DOM has stabilized in a blocked/loading state.
                if (
                    network.auth_dependency_blocked_at is not None
                    and not sample["parsing"]
                    and not network.in_flight
                ):
                    if blocked_stable_since is None or previous_signature != sample["signature"]:
                        blocked_stable_since = now
                    since_block = now - network.auth_dependency_blocked_at
                    since_stable = now - max(blocked_stable_since, network.last_activity)
                    if (
                        (sample["loading"] or not sample["content"])
                        and since_block >= AUTH_BLOCKED_GRACE_SECONDS
                        and since_stable >= AUTH_BLOCKED_GRACE_SECONDS
                    ):
                        auth_blocked_early_stop = True
                        break
                    if (
                        sample["content"]
                        and not sample["loading"]
                        and not sample["fontsPending"]
                        and since_block >= QUIET_SECONDS
                        and since_stable >= QUIET_SECONDS
                    ):
                        auth_blocked_early_stop = True
                        break
                else:
                    blocked_stable_since = None
                if (
                    sample["content"] and not sample["loading"] and not sample["parsing"]
                    and not sample["fontsPending"] and not network.in_flight
                ):
                    if stable_since is None or previous_signature != sample["signature"]:
                        stable_since = now
                    quiet = now - max(stable_since, network.last_activity)
                    # Allow script-driven pages to finish delayed hydration / late errors.
                    # HTTP >= 400 fallback documents only need the normal minimum settle floor.
                    needs_script_floor = sample["executable_scripts"] and (
                        minimum_ms > 0 or status_code < 400
                    )
                    startup_floor = max(minimum_seconds, script_floor) if needs_script_floor else minimum_seconds
                    if quiet >= QUIET_SECONDS and (now - started) >= startup_floor:
                        quiet_ms = round(quiet * 1000)
                        break
                else:
                    stable_since = None
                await asyncio.sleep(min(POLL_SECONDS, max(0, deadline - now)))
    except TimeoutError:
        pass

    reasons = []
    if sample["access_challenge"]:
        reasons.append("The page displayed a human-verification or browser-check challenge.")
    if sample.get("authentication_required"):
        reasons.append("The public page displayed an authentication gate. No credentials were submitted.")
    if auth_blocked_early_stop:
        reasons.append(
            "Required authentication initialization was blocked by the inspection policy. "
            "Stopped waiting early instead of exhausting the readiness window."
        )
    if sample["loading"]:
        reasons.append(
            "A loading indicator remained visible after authentication initialization was blocked."
            if auth_blocked_early_stop
            else "A loading indicator was still visible when the observation window ended."
        )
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
    partial_auth_blocked = bool(auth_blocked_early_stop and sample["content"] and not sample["loading"])
    return Rendering(
        status="partial" if partial_auth_blocked else ("incomplete" if quiet_ms is None else "partial" if reasons else "settled"),
        timed_out=quiet_ms is None and not auth_blocked_early_stop and not sample["access_challenge"] and not sample.get("authentication_required"),
        disposition=(
            "authentication_required" if sample.get("authentication_required") else
            "policy_restricted" if (sample["access_challenge"] or auth_blocked_early_stop) else
            "rendered" if quiet_ms is not None and not reasons else "incomplete"
        ),
        content_visible=bool(sample["content"] and not sample["loading"]),
        content_kind=sample.get("content_kind", "none") if not sample["loading"] else "none",
        large_animated_surface=sample.get("large_animated_surface", False),
        access_challenge=bool(sample["access_challenge"]),
        quiet_ms=quiet_ms,
        sampled_title=sample["title"],
        observed_busy_ms=round((last_busy - busy_since) * 1000)
        if last_busy is not None and busy_since is not None else None,
        waited_ms=round((monotonic() - started) * 1000),
        load_event_ms=sample["loadEvent"],
        dom_content_loaded_ms=sample["domContentLoaded"],
        first_contentful_paint_ms=sample["firstContentfulPaint"],
        reasons=reasons,
    )
