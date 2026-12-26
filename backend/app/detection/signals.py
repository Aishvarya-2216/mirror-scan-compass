"""Capture normalised, detector-ready signals from a live Playwright page.

This is the *only* place in the detection package that talks to a browser. It
turns raw DOM state into the plain-data :class:`PageSignals` structure the
detectors consume, and it is written defensively: any failure returns empty
signals rather than breaking a scan.

It never navigates, never fetches anything and never mutates the page beyond
moving focus (which it restores), so it cannot widen the crawler's network
surface or its resource budget.
"""

from __future__ import annotations

from playwright.async_api import Error as BrowserError
from playwright.async_api import Page

from ..readiness import Rendering
from .models import (
    ElementSignal,
    FailedRequestSignal,
    FormFieldSignal,
    LoadingSignal,
    PageSignals,
    Rect,
)

MAX_ELEMENTS = 200

# The selector mirrors the persona control discovery so both layers reason over
# the same set of interactive elements.
CAPTURE_SELECTOR = (
    'a[href], button, input:not([type="hidden"]), textarea, select, '
    '[role="button"], [role="link"], [role="checkbox"], [role="tab"], '
    "[tabindex], [contenteditable=\"true\"]"
)

# A bounded approximation shared with structured replay. Typed text and
# password values are private data and never a control's accessible name.
# `text` is the precomputed innerText for non-form controls so the caller does
# not have to evaluate innerText twice (once here, once for the text field).
ACCESSIBLE_NAME = r"""
(el, text) => {
    const rawText = (text === undefined || text === null)
        ? (['select', 'input', 'textarea'].includes(el.localName) ? '' : el.innerText)
        : text;
    const ids = (el.getAttribute('aria-labelledby') || '').trim().split(/\s+/).slice(0, 16);
    const referred = ids.map(id => document.getElementById(id)?.textContent || '').join(' ').trim();
    const buttonValue = el.localName === 'input' && ['submit', 'reset', 'button'].includes(el.type)
        ? el.value : '';
    return (referred || el.getAttribute('aria-label')?.trim() ||
        el.labels?.[0]?.innerText?.trim() || (rawText || '').trim() ||
        el.getAttribute('alt') || el.querySelector('img[alt]')?.alt ||
        el.getAttribute('title') || buttonValue || '').trim();
}
"""

CAPTURE_SCRIPT = """
({selector, maxElements, maxInspected, probeFocus}) => {
    const elements = [];
    const nodes = document.querySelectorAll(selector);
    // An open modal deliberately reserves interaction for its own controls.
    const modal = document.querySelector('dialog:modal') ||
        [...document.querySelectorAll('[role="dialog"][aria-modal="true"]')].slice(0, 16)
            .find(dialog => dialog.getClientRects().length && getComputedStyle(dialog).visibility === 'visible');
    const nameOf = """ + ACCESSIBLE_NAME + """;
    const inspectedLimit = Math.min(nodes.length, maxInspected);
    let inspected = 0;

    const vw = innerWidth, vh = innerHeight;
    let hitTests = 0;
    const maxHitTests = 64;
    for (let i = 0; i < inspectedLimit && elements.length < maxElements; i++) {
        inspected++;
        const el = nodes[i];
        if (modal && !modal.contains(el)) continue;
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        const style = getComputedStyle(el);
        const visible = style.visibility !== 'hidden' && style.display !== 'none' &&
            Number(style.opacity) > 0;
        if (!visible) continue;
        // Read the rendered text once and reuse it for both the accessible name
        // and the text signal. innerText forces layout; computing it twice per
        // element roughly doubles the detector cost on heavy DOMs.
        const rawText = ['select', 'input', 'textarea'].includes(el.localName) ? '' : (el.innerText || '');
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const inViewport = cx >= 0 && cy >= 0 && cx < vw && cy < vh;
        let top = null;
        if (inViewport && hitTests < maxHitTests) {
            hitTests++;
            top = document.elementFromPoint(cx, cy);
        }
        const covered = !!(top && top !== el && !el.contains(top));
        elements.push({
            index: i,
            tag: el.localName,
            id: (el.id || '').slice(0, 100),
            test_id: (el.getAttribute('data-testid') || el.getAttribute('data-test') || '').slice(0, 100),
            type: el.type || '',
            role: el.getAttribute('role') || '',
            accessible_name: nameOf(el, rawText).slice(0, 120),
            text: rawText.trim().slice(0, 80),
            href: el.localName === 'a' && el.href ? el.href : null,
            disabled: el.matches(':disabled, [aria-disabled="true"]') || !!el.closest('[inert]'),
            visible: true,
            tab_index: el.tabIndex,
            in_tab_order: el.tabIndex >= 0,
            center_covered: covered,
            covering: covered && top ? (top.id ? '#' + top.id : top.localName) : null,
            rect: {x: r.left, y: r.top, width: r.width, height: r.height},
        });
    }

    // Second pass: focus styling. Only elements actually reachable by keyboard
    // are measured, because a control outside the tab order is a separate issue.
    const focusOrder = [];
    const original = document.activeElement;
    for (const record of probeFocus ? elements : []) {
        if (!record.in_tab_order) continue;
        const el = nodes[record.index];
        let indicator = true;
        try {
            // ComputedStyle is live. Snapshot values before moving focus.
            const before = getComputedStyle(el);
            const colors = [before.backgroundColor, before.color, before.borderColor];
            el.focus({preventScroll: true});
            if (document.activeElement === el) {
                const fs = getComputedStyle(el);
                const outline = !['none', 'hidden'].includes(fs.outlineStyle) &&
                    parseFloat(fs.outlineWidth) > 0 &&
                    fs.outlineColor !== 'rgba(0, 0, 0, 0)';
                indicator = outline || fs.boxShadow !== 'none' ||
                    fs.backgroundColor !== colors[0] || fs.color !== colors[1] ||
                    fs.borderColor !== colors[2];
                focusOrder.push(record.index);
            }
        } catch (error) {
            indicator = true;
        }
        record.has_focus_style = indicator;
    }
    if (probeFocus && document.activeElement !== original) {
        document.activeElement?.blur();
        original?.focus({preventScroll: true});
    }

    const overflow = Math.max(
        0,
        document.documentElement.scrollWidth - document.documentElement.clientWidth
    );

    const busySelectors =
        '[aria-busy="true"], [role="progressbar"], .spinner, .loading, ' +
        '[data-pending]:not([data-pending="0"])';
    const busy = [...document.querySelectorAll(busySelectors)].slice(0, 64).some((el) => {
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        if (el.localName === 'progress' && el.position === 1) return false;
        return !!(r.width && r.height) && s.visibility !== 'hidden' && s.display !== 'none';
    });

    const fields = [...document.querySelectorAll('input, textarea, select')]
        .slice(0, maxElements)
        .map((el) => ({
            id: (el.id || '').slice(0, 100),
            field_type: el.type || el.localName,
            required: !!(el.required || el.getAttribute('aria-required') === 'true'),
            value_kind: el.value === '' ? 'empty' : 'filled',
            validity_valid: el.validity ? el.validity.valid : true,
        }));

    return {
        elements,
        focus_order: focusOrder,
        horizontal_overflow_px: overflow,
        viewport: {width: innerWidth, height: innerHeight},
        form_fields: fields,
        loading_busy: busy,
    };
}
"""


def failed_request_signal(request) -> FailedRequestSignal:
    """Convert a crawler :class:`FailedRequest` into a detector signal.

    A request refused by MIRROR's own isolation is flagged ``policy_blocked`` so
    detectors never report it as a website defect.
    """
    error = getattr(request, "error", "") or ""
    return FailedRequestSignal(
        url=request.url,
        method=request.method,
        status_code=request.status_code,
        error=error,
        policy_blocked=getattr(request, "policy_blocked", False) or "ERR_BLOCKED_BY_CLIENT" in error,
    )


def observation_signals(observation, *, device: str) -> PageSignals:
    """Build HTTP and console signals without accessing the renderer."""
    return PageSignals(
        url=observation.url,
        title=observation.title,
        status_code=observation.status_code,
        javascript_errors=list(observation.javascript_errors),
        failed_requests=[
            failed_request_signal(request) for request in observation.failed_requests
        ],
        internal_links=list(observation.internal_links),
        load_duration_ms=observation.load_duration_ms,
        device=device,
        loading=LoadingSignal(pending=False, completed=True),
    )


async def capture_signals(
    page: Page, observation, *, device: str = "desktop", probe_focus: bool = False,
    max_inspected: int = 1500,
) -> PageSignals:
    """Return detector signals for the current page state.

    ``observation`` is the crawler's :class:`PageObservation`; only its plain
    fields are read. Any browser error yields empty signals with the observation
    data still attached.

    ``max_inspected`` bounds the DOM nodes walked by the capture script. The
    page normally yields far fewer interactive controls than this, so ordinary
    scans are unaffected, but it prevents an unbounded walk on pathological DOMs.
    """
    signals = observation_signals(observation, device=device)

    try:
        raw = await page.evaluate(
            CAPTURE_SCRIPT,
            {"selector": CAPTURE_SELECTOR, "maxElements": MAX_ELEMENTS,
             "maxInspected": max_inspected, "probeFocus": probe_focus},
        )
    except BrowserError:
        return signals

    viewport = page.viewport_size or raw.get("viewport", {})
    signals.viewport = {"width": int(viewport.get("width", 0)), "height": int(viewport.get("height", 0))}
    signals.horizontal_overflow_px = int(raw.get("horizontal_overflow_px", 0))
    signals.focus_order = [int(index) for index in raw.get("focus_order", [])]
    signals.focus_observed = probe_focus
    signals.elements = [
        ElementSignal(
            index=row["index"],
            tag=row["tag"],
            id=row["id"],
            test_id=row.get("test_id", ""),
            type=row["type"],
            role=row["role"],
            accessible_name=row["accessible_name"],
            text=row["text"],
            href=row["href"],
            disabled=row["disabled"],
            visible=row["visible"],
            tab_index=row["tab_index"],
            in_tab_order=row["in_tab_order"],
            has_focus_style=row.get("has_focus_style", True),
            center_covered=row["center_covered"],
            covering=row["covering"],
            rect=Rect(**row["rect"]),
        )
        for row in raw.get("elements", [])
    ]
    signals.form_fields = [
        FormFieldSignal(**row) for row in raw.get("form_fields", [])
    ]
    busy = bool(raw.get("loading_busy", False))
    signals.loading = LoadingSignal(
        indicator_present=busy, pending=busy, completed=not busy
    )
    return signals


def apply_rendering_signals(signals: PageSignals, rendering: Rendering | None) -> None:
    if rendering is None:
        return
    signals.load_event_ms = rendering.load_event_ms
    signals.dom_content_loaded_ms = rendering.dom_content_loaded_ms
    if rendering.observed_busy_ms is not None:
        signals.loading = LoadingSignal(
            indicator_present=True, pending=True, completed=False,
            pending_ms=rendering.observed_busy_ms,
        )
