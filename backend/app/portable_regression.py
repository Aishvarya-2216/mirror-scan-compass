"""Portable Playwright regression test generator for live and verified findings."""

from __future__ import annotations

import json
from dataclasses import dataclass

SUPPORTED_PORTABLE_CATEGORIES = frozenset(
    {"http_error", "mobile_overflow", "javascript_exception", "broken_link"}
)


@dataclass(frozen=True, slots=True)
class PortableTestSpec:
    finding_id: str
    title: str
    base_url: str
    path: str
    category: str = "http_error"
    expected_status: int = 200
    mobile: bool = False


def _test_body(spec: PortableTestSpec) -> str | None:
    if spec.category not in SUPPORTED_PORTABLE_CATEGORIES:
        return None
    safe_title = json.dumps(spec.title)
    safe_path = spec.path if spec.path.startswith("/") else f"/{spec.path}"
    destination = f"BASE_URL.replace(/\\/$/, '') + {json.dumps(safe_path)}"
    if spec.category == "mobile_overflow":
        assertion_block = (
            f'  await page.goto({destination}, {{ waitUntil: "domcontentloaded" }});\n'
            "  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);\n"
            "  expect(overflow).toBe(false);\n"
        )
    elif spec.category == "javascript_exception":
        assertion_block = (
            "  const errors: string[] = [];\n"
            '  page.on("pageerror", (err) => errors.push(err.message));\n'
            f'  await page.goto({destination}, {{ waitUntil: "domcontentloaded" }});\n'
            "  expect(errors).toEqual([]);\n"
        )
    else:
        assertion_block = (
            f'  const response = await page.goto({destination}, {{ waitUntil: "domcontentloaded" }});\n'
            "  expect(response).not.toBeNull();\n"
            "  expect(response!.status()).toBeLessThan(400);\n"
            '  await expect(page.locator("body")).toBeVisible();\n'
        )

    return (
        f"// Finding: {spec.finding_id} ({spec.category})\n"
        f'test({safe_title}, async ({{ page }}) => {{\n'
        f"{assertion_block}"
        "});\n"
    )


def render_portable_playwright_spec(spec: PortableTestSpec) -> str | None:
    body = _test_body(spec)
    if body is None:
        return None
    device_block = (
        "test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });\n\n"
        if spec.mobile
        else ""
    )
    return (
        'import { test, expect } from "@playwright/test";\n\n'
        '// Run: MIRROR_BASE_URL="<target-origin>" npx playwright test\n'
        f'const BASE_URL = process.env.MIRROR_BASE_URL ?? {json.dumps(spec.base_url)};\n\n'
        f"{device_block}"
        f"{body}"
    )


def render_combined_portable_spec(specs: list[PortableTestSpec]) -> str | None:
    supported = [(s, _test_body(s)) for s in specs]
    blocks = [(s, b) for s, b in supported if b is not None]
    if not blocks:
        return None
    base_url = blocks[0][0].base_url
    mobile = any(s.mobile for s, _ in blocks)
    device_block = (
        "test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });\n\n"
        if mobile
        else ""
    )
    return (
        'import { test, expect } from "@playwright/test";\n\n'
        '// Run: MIRROR_BASE_URL="<target-origin>" npx playwright test\n'
        f'const BASE_URL = process.env.MIRROR_BASE_URL ?? {json.dumps(base_url)};\n\n'
        f"{device_block}"
        + "\n".join(b for _, b in blocks)
    )
