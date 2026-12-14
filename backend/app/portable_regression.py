"""Portable Playwright regression test generator for live and verified findings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PortableTestSpec:
    finding_id: str
    title: str
    base_url: str
    path: str
    category: str = "http_error"
    expected_status: int = 200
    mobile: bool = False


def render_portable_playwright_spec(spec: PortableTestSpec) -> str:
    safe_title = spec.title.replace('"', '\\"')
    safe_path = spec.path if spec.path.startswith("/") else f"/{spec.path}"
    device_block = (
        "test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });\n\n"
        if spec.mobile
        else ""
    )

    if spec.category == "mobile_overflow":
        assertion_block = (
            '  await page.goto(`${BASE_URL}' + safe_path + '`, { waitUntil: "domcontentloaded" });\n'
            "  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);\n"
            "  expect(overflow).toBe(false);\n"
        )
    elif spec.category == "javascript_exception":
        assertion_block = (
            "  const errors: string[] = [];\n"
            '  page.on("pageerror", (err) => errors.push(err.message));\n'
            '  await page.goto(`${BASE_URL}' + safe_path + '`, { waitUntil: "domcontentloaded" });\n'
            "  expect(errors).toEqual([]);\n"
        )
    else:
        assertion_block = (
            '  const response = await page.goto(`${BASE_URL}' + safe_path + '`, { waitUntil: "domcontentloaded" });\n'
            "  expect(response).not.toBeNull();\n"
            "  expect(response!.status()).toBeLessThan(400);\n"
            '  await expect(page.locator("body")).toBeVisible();\n'
        )

    return (
        'import { test, expect } from "@playwright/test";\n\n'
        f"// Finding: {spec.finding_id} ({spec.category})\n"
        '// Run: MIRROR_BASE_URL="<target-origin>" npx playwright test\n'
        f'const BASE_URL = process.env.MIRROR_BASE_URL ?? "{spec.base_url}";\n\n'
        f"{device_block}"
        f'test("{safe_title}", async ({{ page }}) => {{\n'
        f"{assertion_block}"
        "});\n"
    )
