"""Run a bounded axe-core check in an isolated Chromium world."""

from __future__ import annotations

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Literal

from playwright.async_api import Error as BrowserError, Page
from pydantic import BaseModel, Field, ValidationError


class AccessibilityRule(BaseModel):
    rule: str
    impact: str | None
    elements: list[str]


class AccessibilityAudit(BaseModel):
    status: Literal["complete", "unsupported", "inconclusive"]
    rules_checked: int = 0
    violations: list[AccessibilityRule] = Field(default_factory=list)
    manual_review: list[str] = Field(default_factory=list)
    reason: str | None = None


@lru_cache(maxsize=1)
def axe_source() -> str:
    return Path(__file__).with_name("vendor").joinpath("axe.min.js").read_text(encoding="utf-8")


async def audit_accessibility(page: Page) -> AccessibilityAudit:
    session = await page.context.new_cdp_session(page)
    try:
        tree = await session.send("Page.getFrameTree")
        world = await session.send("Page.createIsolatedWorld", {
            "frameId": tree["frameTree"]["frame"]["id"], "worldName": "mirror-accessibility",
        })
        context = world["executionContextId"]
        size = await session.send("Runtime.evaluate", {
            "contextId": context, "expression": "document.getElementsByTagName('*').length",
            "returnByValue": True,
        })
        if size["result"]["value"] > 6000:
            return AccessibilityAudit(status="unsupported", reason="The document exceeds the axe-core DOM limit.")
        injection = await session.send("Runtime.evaluate", {"contextId": context, "expression": axe_source()})
        if "exceptionDetails" in injection:
            raise ValueError("axe initialization failed")
        result = await session.send("Runtime.evaluate", {
            "contextId": context, "awaitPromise": True, "returnByValue": True,
            "expression": """(async () => {
                const result = await axe.run({ iframes: false, runOnly: {
                  type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
                }, selectors: true });
                return {
                  status: 'complete',
                  rules_checked: result.passes.length + result.violations.length + result.incomplete.length,
                  violations: result.violations.slice(0, 24).map(rule => ({
                    rule: rule.id, impact: rule.impact ?? null,
                    elements: rule.nodes.slice(0, 8).map(node => node.target.join(' ').slice(0, 160))
                  })),
                  manual_review: result.incomplete.slice(0, 24).map(rule => rule.id)
                };
            })()""",
        })
        return AccessibilityAudit.model_validate(result["result"]["value"])
    except (TimeoutError, BrowserError, KeyError, ValueError, ValidationError):
        return AccessibilityAudit(status="inconclusive", reason="axe-core did not complete within the audit budget.")
    finally:
        try:
            async with asyncio.timeout(0.25):
                await session.detach()
        except (TimeoutError, BrowserError):
            pass
