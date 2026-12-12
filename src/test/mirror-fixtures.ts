/**
 * Shapes shared by the Phase 6 frontend tests.
 *
 * Every object built here matches a contract in `mirror-contracts.ts`
 * field-for-field — the same contracts the server adapter validates real
 * backend responses against. Nothing sample-only is added, so a component
 * exercised with these fixtures is exercised with data shaped exactly like a
 * genuine scan response.
 */

import type {
  BugFinding,
  CrawlResult,
  DemoReplayEntry,
  DemoReplayResult,
  GeneratedTest,
  NavigationGraph,
  RegressionSuite,
  ReplayResult,
} from "@/lib/mirror-contracts";
import type { ScanRun } from "@/lib/scan-history";

export const TARGET = "https://fixture.mirror.test/";
export const CART = `${TARGET}cart`;
export const MISSING = `${TARGET}offers/summer`;

export function makeBug(over: Partial<BugFinding> = {}): BugFinding {
  return {
    fingerprint: "fp-default",
    title: "Default finding",
    description: "A finding used by the frontend test suite.",
    category: "broken_link",
    severity: "medium",
    confidence: "high",
    verification: "confirmed",
    url: `${TARGET}products`,
    persona: "normal",
    device: "desktop",
    viewport: { width: 1440, height: 900 },
    expected: "The link resolves to a published page.",
    actual: "The destination answers 404.",
    repro_steps: [{ index: 1, action: "Open the page", expected: "It renders", actual: "It renders" }],
    evidence: [{ kind: "network", summary: "GET /offers/summer returned 404", data: { status_code: 404 } }],
    observations: [],
    remediation: "Republish the campaign page.",
    personas: ["normal"],
    locations: [`${TARGET}products`],
    occurrences: 1,
    ...over,
  };
}

export function makeGraph(): NavigationGraph {
  return {
    nodes: [
      { url: TARGET, depth: 0, state: "scanned", status_code: 200 },
      { url: `${TARGET}products`, depth: 1, state: "scanned", status_code: 200 },
      { url: CART, depth: 2, state: "scanned", status_code: 200 },
      { url: MISSING, depth: 1, state: "failed", status_code: 404 },
    ],
    edges: [
      { source: TARGET, target: `${TARGET}products` },
      { source: TARGET, target: MISSING },
      { source: `${TARGET}products`, target: CART },
    ],
  };
}

export function makeCrawl(over: Partial<CrawlResult> = {}): CrawlResult {
  return {
    start_url: TARGET,
    graph: makeGraph(),
    pages: [
      {
        url: TARGET,
        title: "Fixture home",
        status_code: 200,
        internal_links: [`${TARGET}products`, MISSING],
        javascript_errors: [],
        failed_requests: [],
        load_duration_ms: 210,
      },
      {
        url: `${TARGET}products`,
        title: "Fixture products",
        status_code: 200,
        internal_links: [CART],
        javascript_errors: ["Uncaught TypeError: Cannot read properties of null (reading 'focus')"],
        failed_requests: [{ url: `${TARGET}img/hero.png`, method: "GET", status_code: 404, error: "" }],
        load_duration_ms: 340,
      },
    ],
    findings: [
      { kind: "broken_link", url: MISSING, message: "HTTP 404", status_code: 404, path: [TARGET, MISSING] },
    ],
    limits_reached: [],
    requests_used: 7,
    response_bytes: 91_240,
    bugs: [makeBug()],
    ...over,
  };
}

export function makeGeneratedTest(over: Partial<GeneratedTest> = {}): GeneratedTest {
  return {
    test_id: "regression-1",
    bug_fingerprint: "fp-default",
    category: "broken_link",
    severity: "medium",
    confidence: "high",
    verification: "confirmed",
    title: "Footer link resolves to a published page",
    description: "The crawler observed a 404 on a link the page renders.",
    target_url: MISSING,
    preconditions: [],
    viewport: { width: 1440, height: 900 },
    device: "desktop",
    persona: "crawler",
    locators: [{ strategy: "role_name", value: "link", name: "Summer offers", unique: true, note: "" }],
    actions: [{ kind: "goto", locator: null, url: MISSING, value: "", state: "", timeout_ms: 5000, description: "Open the affected page" }],
    assertions: [
      { kind: "response_ok", locator: null, expected: "200", description: "The destination answers successfully", match: "", max_overflow_px: 0 },
    ],
    playwright_source: [
      'import { test, expect } from "@playwright/test";',
      "",
      'test("Footer link resolves to a published page", async ({ page }) => {',
      `  await page.goto(${JSON.stringify(MISSING)});`,
      '  await expect(page.getByRole("link", { name: "Summer offers" })).toBeVisible();',
      "});",
    ].join("\n"),
    generation_status: "generated",
    replay_status: "not_run",
    execution_duration_ms: null,
    failure_evidence: [],
    unsupported_conditions: [],
    notes: [],
    ...over,
  };
}

export function makeSuite(over: Partial<RegressionSuite> = {}): RegressionSuite {
  const tests = [makeGeneratedTest()];
  return {
    target_url: TARGET,
    tests,
    generated: tests.length,
    unsupported: 0,
    duration_ms: 12,
    playwright_source: tests[0]!.playwright_source,
    unsupported_json: "{}",
    ...over,
  };
}

export function makeReplayResult(over: Partial<ReplayResult> = {}): ReplayResult {
  return {
    test_id: "regression-1",
    target_url: MISSING,
    outcome: "failed",
    duration_ms: 480,
    assertions_run: 1,
    assertions_passed: 0,
    failed_assertion: "expect(response.ok())",
    message: "The destination answered 404.",
    evidence: ["GET /offers/summer -> 404"],
    console_errors: [],
    failed_requests: [],
    locator_matches: {},
    ...over,
  };
}

export function makeReplayEntry(over: Partial<DemoReplayEntry> = {}): DemoReplayEntry {
  return {
    test: makeGeneratedTest(),
    buggy: makeReplayResult({ outcome: "failed" }),
    corrected: makeReplayResult({ outcome: "passed", assertions_passed: 1, failed_assertion: "", message: "" }),
    ...over,
  };
}

export function makeReplay(over: Partial<DemoReplayResult> = {}): DemoReplayResult {
  const entries = [makeReplayEntry()];
  return {
    target_url: TARGET,
    generated: 1,
    unsupported: 0,
    entries,
    duration_ms: 960,
    ...over,
  };
}

export function makeRun(over: Partial<ScanRun> = {}): ScanRun {
  return {
    id: "run-1",
    kind: "demo",
    label: "Demonstration · broken-link",
    targetUrl: TARGET,
    startedAt: "2026-12-12T09:00:00.000Z",
    durationMs: 1_500,
    crawl: makeCrawl(),
    screenshot: null,
    suite: null,
    replay: null,
    simulation: null,
    fixture: "buggy",
    demoRequest: { fixture: "buggy", path: "/index.html", max_depth: 1, max_pages: 5, include_screenshot: false },
    ...over,
  };
}

/** A real 1x1 PNG body (already base64), used to prove screenshot handling. */
export const PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8AAAwAB/AF/7cS0AAAAAElFTkSuQmCC";
