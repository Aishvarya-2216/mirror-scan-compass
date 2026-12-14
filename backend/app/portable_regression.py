"""Portable Playwright regression test generator for live and verified findings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PortableTestSpec:
    finding_id: str
    title: str
    base_url: str
    path: str
    expected_status: int = 200
    mobile: bool = False


def render_portable_playwright_spec(spec: PortableTestSpec) -> str:
    safe_title = spec.title.replace('"', '\\"')
    safe_path = spec.path if spec.path.startswith("/") else f"/{spec.path}"
    device_block = (
        'test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });\n\n'
        if spec.mobile
        else ""
    )
    return (
        'import { test, expect } from "@playwright/test";\n\n'
        f"// Finding: {spec.finding_id}\n"
        '// Run: MIRROR_BASE_URL="<target-origin>" npx playwright test\n'
        f'const BASE_URL = process.env.MIRROR_BASE_URL ?? "{spec.base_url}";\n\n'
        f"{device_block}"
        f'test("{safe_title}", async ({{ page }}) => {{\n'
        f'  const response = await page.goto(`${{BASE_URL}}{safe_path}`, {{ waitUntil: "domcontentloaded" }});\n'
        "  expect(response).not.toBeNull();\n"
        f"  expect(response!.status()).toBe({spec.expected_status});\n"
        '  await expect(page.locator("body")).toBeVisible();\n'
        "});\n"
    )
