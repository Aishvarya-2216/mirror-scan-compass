"""Discover controls on any approved page. Grant actions only on a trusted copy."""

from hashlib import sha256
from pathlib import Path

from playwright.async_api import Page

from ..network import Network
from ..policy import origin
from .models import Control

FIXTURE = Path(__file__).resolve().parents[2] / "fixture" / "personas" / "index.html"
SELECTOR = 'a[href], button, input:not([type="hidden"]), textarea, select, [role="button"], [role="link"], [tabindex], [contenteditable="true"]'

# The index includes hidden controls so the same selector can identify focus.
DISCOVER = """
selector => {
    const result = [];
    const elements = document.querySelectorAll(selector);
    for (let index = 0; index < elements.length && result.length < 100; index++) {
        const el = elements[index];
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height || getComputedStyle(el).visibility !== 'visible') continue;
        const x = r.left + r.width / 2, y = r.top + r.height / 2;
        let position = 'visible';
        if (r.left < 0 || r.right > document.documentElement.clientWidth)
            position = 'outside_width';
        else if (y < 0 || y >= innerHeight) position = 'offscreen';
        else if (!el.contains(document.elementFromPoint(x, y))) position = 'covered';
        const label = el.getAttribute('aria-label') || el.labels?.[0]?.innerText ||
            el.innerText || el.getAttribute('title') || '';
        result.push({
            index, id: el.id.slice(0, 100), tag: el.localName, type: el.type || '',
            label: label.trim().slice(0, 120),
            href: el.localName === 'a' && el.href.length <= 2048 ? el.href : null,
            disabled: el.matches(':disabled, [aria-disabled="true"]') || !!el.closest('[inert]'),
            tab_index: el.tabIndex, position,
        });
    }
    return result;
}
"""

FOCUS = """
selector => {
    const el = document.activeElement;
    const style = getComputedStyle(el);
    const outline = !['none', 'hidden'].includes(style.outlineStyle) &&
        parseFloat(style.outlineWidth) > 0 && style.outlineColor !== 'rgba(0, 0, 0, 0)';
    return {index: [...document.querySelectorAll(selector)].indexOf(el),
            indicator: outline || style.boxShadow !== 'none'};
}
"""


def reviewed_fixture(page: Page, network: Network) -> bool:
    """Never trust labels, IDs, data attributes or an origin alone as permission."""
    target = network.target
    return (
        target.address.is_loopback
        and page.url == str(target.url) == origin(target.url) + "/personas/"
        and FIXTURE.is_file()
        and network.document_digest == sha256(FIXTURE.read_bytes()).digest()
    )


async def discover(page: Page, network: Network, links: list[str]) -> list[Control]:
    raw = await page.evaluate(DISCOVER, SELECTOR)
    controls = [Control.model_validate(row) for row in raw[:100]]
    # The page cannot opt itself into interactions, including by supplying
    # fields in script output. Never use an unapproved ID as a selector.
    for item in controls:
        item.permission = None
    network.allowed_after_load = frozenset()
    if not reviewed_fixture(page, network):
        return controls

    base = page.url
    network.allowed_after_load = frozenset([base + "preview.json"])
    for item in controls:
        if item.disabled or item.position in {"outside_width", "covered"}:
            continue
        if item.tag == "button" and item.type == "button":
            if item.id in {"filters", "tips"}:
                item.permission = "toggle"
            elif item.id == "preview":
                item.permission = "preview"
        elif item.tag == "input" and item.type == "email" and item.id == "contact":
            item.permission = "email"
        elif (
            item.tag == "a"
            and item.id in {"help", "explore"}
            and item.href == base + item.id + ".html"
            and item.href in links
        ):
            item.permission = "follow"
    return controls
