/**
 * The demonstration dataset.
 *
 * This is the *only* place in the app that contains invented numbers, and it is
 * clearly labelled as sample data everywhere it appears (`DEMO DATA` badges,
 * "no scan was run" copy). It exists because the specification asks for a demo
 * mode recruiters can explore without starting a real scan.
 *
 * It is deliberately shaped exactly like the backend's `CrawlResult` and
 * `RegressionSuite`, so demo mode and live mode are rendered by the same
 * components — the UI cannot accidentally depend on sample-only fields.
 *
 * Live results never come from here; they come from `mirror-api.ts`.
 */

import type {
  BugFinding,
  CrawlResult,
  Evidence,
  RegressionSuite,
  ReproductionStep,
  Severity,
  Verification,
} from "./mirror-contracts";
import type { ScanHistoryEntry, ScanRun } from "./scan-history";

export const SAMPLE_TARGET = "https://shop.mirror-demo.dev/";

function evidence(kind: string, summary: string, data: Record<string, unknown> = {}): Evidence {
  return { kind, summary, data };
}

function step(index: number, action: string, expected: string | null, actual: string | null): ReproductionStep {
  return { index, action, expected, actual };
}

interface SampleFindingInput {
  fingerprint: string;
  title: string;
  description: string;
  category: BugFinding["category"];
  severity: Severity;
  confidence: BugFinding["confidence"];
  verification: Verification;
  url: string;
  persona: string;
  personas?: string[];
  device?: string;
  expected: string;
  actual: string;
  repro: ReproductionStep[];
  evidence: Evidence[];
  remediation: string;
  occurrences?: number;
}

function finding(input: SampleFindingInput): BugFinding {
  return {
    fingerprint: input.fingerprint,
    title: input.title,
    description: input.description,
    category: input.category,
    severity: input.severity,
    confidence: input.confidence,
    verification: input.verification,
    url: input.url,
    persona: input.persona,
    device: input.device ?? "desktop",
    viewport: input.device === "mobile" ? { width: 390, height: 844 } : { width: 1440, height: 900 },
    expected: input.expected,
    actual: input.actual,
    repro_steps: input.repro,
    evidence: input.evidence,
    observations: [],
    remediation: input.remediation,
    personas: input.personas ?? [input.persona],
    locations: [input.url],
    occurrences: input.occurrences ?? 1,
  };
}

export const SAMPLE_BUGS: BugFinding[] = [
  finding({
    fingerprint: "sample-obstructed-checkout",
    title: "Continue to checkout is covered by the promotional banner",
    description:
      "The sticky promotion overlay paints over the primary action on the cart page, so a click lands on the banner instead of the button.",
    category: "obstructed_control",
    severity: "high",
    confidence: "high",
    verification: "confirmed",
    url: `${SAMPLE_TARGET}cart`,
    persona: "impatient",
    personas: ["impatient", "normal"],
    expected: "Clicking Continue to checkout opens the checkout page.",
    actual: "The click is intercepted by the .promo-banner overlay; the URL does not change.",
    repro: [
      step(1, "Open /cart with one item in the basket", "The cart renders with a summary", "The cart renders"),
      step(2, "Scroll to the order summary", "The primary action is reachable", "A promotion banner covers it"),
      step(3, "Click “Continue to checkout”", "The checkout page loads", "The banner absorbs the click"),
    ],
    evidence: [
      evidence("dom", "Element centre is covered by .promo-banner", { covering: ".promo-banner", element_center_covered: true }),
      evidence("metric", "Two personas reproduced the same interception", { personas: ["impatient", "normal"] }),
    ],
    remediation: "Give the promotional banner a lower stacking order than the action bar, or reserve space for it in the layout.",
  }),
  finding({
    fingerprint: "sample-login-no-feedback",
    title: "Sign-in form gives no feedback for an invalid address",
    description:
      "The login form accepts a malformed email and reloads without explaining what needs to change.",
    category: "form_validation",
    severity: "medium",
    confidence: "medium",
    verification: "confirmed",
    url: `${SAMPLE_TARGET}account/login`,
    persona: "confused",
    expected: "Submitting “hello” shows a message describing the problem.",
    actual: "The form submits and the page reloads with no visible message.",
    repro: [
      step(1, "Open /account/login", "The sign-in form is visible", "The sign-in form is visible"),
      step(2, "Type “hello” in the email field", "The field accepts input", "The field accepts input"),
      step(3, "Submit the form", "A validation message appears", "No message appears"),
    ],
    evidence: [
      evidence("dom", "No element matching [role=alert] appeared after submit", { alerts_found: 0 }),
      evidence("console", "The handler threw while updating state", { message: "Cannot read properties of null (reading 'focus')" }),
    ],
    remediation: "Render an inline error next to the field and move focus to it on submit.",
  }),
  finding({
    fingerprint: "sample-broken-promo-link",
    title: "Footer link “Summer offers” points at a missing page",
    description: "A footer link targets /offers/summer, which returns HTTP 404.",
    category: "broken_link",
    severity: "low",
    confidence: "high",
    verification: "confirmed",
    url: `${SAMPLE_TARGET}`,
    persona: "normal",
    expected: "The link resolves to a published page.",
    actual: "The destination answers 404.",
    repro: [step(1, "Open the home page", "The footer renders", "The footer renders"), step(2, "Follow “Summer offers”", "A campaign page loads", "A 404 response is returned")],
    evidence: [evidence("network", "GET /offers/summer returned 404", { status_code: 404 })],
    remediation: "Republish the campaign page or point the link at the current offers index.",
  }),
  finding({
    fingerprint: "sample-mobile-overflow",
    title: "Pricing table widens the page on a phone viewport",
    description: "A fixed-width pricing panel forces horizontal scrolling at 390 px.",
    category: "mobile_overflow",
    severity: "medium",
    confidence: "low",
    verification: "suspected",
    url: `${SAMPLE_TARGET}products`,
    persona: "mobile",
    device: "mobile",
    expected: "The page respects the 390 px viewport.",
    actual: "The document is 46 px wider than the layout viewport.",
    repro: [step(1, "Open /products at 390 × 844", "No horizontal scrolling", "The page scrolls sideways by 46 px")],
    evidence: [evidence("metric", "scrollWidth exceeded clientWidth", { scroll_width: 436, client_width: 390 })],
    remediation: "Let the pricing table wrap or scroll inside its own container.",
  }),
];

export const SAMPLE_CRAWL: CrawlResult = {
  start_url: SAMPLE_TARGET,
  graph: {
    nodes: [
      { url: `${SAMPLE_TARGET}`, depth: 0, state: "scanned", status_code: 200 },
      { url: `${SAMPLE_TARGET}products`, depth: 1, state: "scanned", status_code: 200 },
      { url: `${SAMPLE_TARGET}account/login`, depth: 1, state: "scanned", status_code: 200 },
      { url: `${SAMPLE_TARGET}cart`, depth: 2, state: "scanned", status_code: 200 },
      { url: `${SAMPLE_TARGET}offers/summer`, depth: 2, state: "failed", status_code: 404 },
    ],
    edges: [
      { source: `${SAMPLE_TARGET}`, target: `${SAMPLE_TARGET}products` },
      { source: `${SAMPLE_TARGET}`, target: `${SAMPLE_TARGET}account/login` },
      { source: `${SAMPLE_TARGET}`, target: `${SAMPLE_TARGET}offers/summer` },
      { source: `${SAMPLE_TARGET}products`, target: `${SAMPLE_TARGET}cart` },
      { source: `${SAMPLE_TARGET}account/login`, target: `${SAMPLE_TARGET}cart` },
    ],
  },
  pages: [
    {
      url: `${SAMPLE_TARGET}`,
      title: "Northstar — Everyday essentials",
      status_code: 200,
      internal_links: [`${SAMPLE_TARGET}products`, `${SAMPLE_TARGET}account/login`],
      javascript_errors: [],
      failed_requests: [],
      load_duration_ms: 812,
    },
    {
      url: `${SAMPLE_TARGET}products`,
      title: "All products",
      status_code: 200,
      internal_links: [`${SAMPLE_TARGET}cart`],
      javascript_errors: [],
      failed_requests: [{ url: `${SAMPLE_TARGET}img/hero@2x.png`, method: "GET", status_code: 404, error: "" }],
      load_duration_ms: 1180,
    },
    {
      url: `${SAMPLE_TARGET}account/login`,
      title: "Sign in",
      status_code: 200,
      internal_links: [`${SAMPLE_TARGET}cart`],
      javascript_errors: ["Uncaught TypeError: Cannot read properties of null (reading 'focus')"],
      failed_requests: [],
      load_duration_ms: 640,
    },
    {
      url: `${SAMPLE_TARGET}cart`,
      title: "Your order",
      status_code: 200,
      internal_links: [],
      javascript_errors: [],
      failed_requests: [],
      load_duration_ms: 903,
    },
  ],
  findings: [
    { kind: "broken_link", url: `${SAMPLE_TARGET}offers/summer`, message: "HTTP 404", status_code: 404, path: [SAMPLE_TARGET, `${SAMPLE_TARGET}offers/summer`] },
    { kind: "network_error", url: `${SAMPLE_TARGET}img/hero@2x.png`, message: "GET failed with 404", status_code: 404, path: [SAMPLE_TARGET, `${SAMPLE_TARGET}products`] },
  ],
  limits_reached: [],
  requests_used: 14,
  response_bytes: 284_311,
  bugs: SAMPLE_BUGS,
};

export const SAMPLE_SUITE: RegressionSuite = {
  target_url: SAMPLE_TARGET,
  tests: SAMPLE_BUGS.slice(0, 2).map((bug, index) => ({
    test_id: `sample-regression-${index + 1}`,
    bug_fingerprint: bug.fingerprint,
    category: bug.category,
    severity: bug.severity,
    confidence: bug.confidence,
    verification: bug.verification,
    title: bug.title,
    description: bug.description,
    target_url: bug.url,
    preconditions: [],
    viewport: bug.viewport,
    device: bug.device,
    persona: bug.persona,
    locators: [{ strategy: "role_name", value: "button", name: "Continue to checkout", unique: true, note: "" }],
    actions: [{ kind: "goto", locator: null, url: bug.url, value: "", state: "", timeout_ms: 5000, description: "Open the affected page" }],
    assertions: [
      {
        kind: "locator_clickable",
        locator: { strategy: "role_name", value: "button", name: "Continue to checkout", unique: null, note: "" },
        expected: "The primary action accepts a click",
        description: "The primary action is clickable",
        match: "",
        max_overflow_px: 0,
      },
    ],
    playwright_source: [
      'import { test, expect } from "@playwright/test";',
      "",
      "// Sample data. This file was written for the interface preview; no scan",
      "// produced it and it has never been executed.",
      `test(${JSON.stringify(bug.title)}, async ({ page }) => {`,
      `  await page.goto(${JSON.stringify(bug.url)});`,
      `  await expect(page.getByRole("button", { name: "Continue to checkout" })).toBeClickable();`,
      "});",
    ].join("\n"),
    generation_status: "generated",
    replay_status: "not_run",
    execution_duration_ms: null,
    failure_evidence: [],
    unsupported_conditions: [],
    notes: ["Sample data: this test was not generated by a scan."],
  })),
  generated: 2,
  unsupported: 1,
  duration_ms: 41,
  playwright_source: [
    'import { test, expect } from "@playwright/test";',
    "",
    'test("Continue to checkout is reachable", async ({ page }) => {',
    "  await page.goto(`${SAMPLE_TARGET}cart`);",
    "",
    '  await expect(page.getByRole("button", { name: "Continue to checkout" })).toBeClickable();',
    "});",
  ].join("\n"),
  unsupported_json: JSON.stringify({ unsupported: ["Sample data only"] }, null, 2),
};

/** Sample metadata rows for the demo dashboard. Clearly labelled as sample. */
export const SAMPLE_HISTORY: readonly ScanHistoryEntry[] = [
  {
    id: "sample-1",
    kind: "demo",
    label: "Sample · Northstar storefront",
    targetUrl: SAMPLE_TARGET,
    pages: 5,
    findings: 4,
    confirmed: 3,
    suspected: 1,
    urgent: 1,
    bySeverity: { critical: 0, high: 1, medium: 2, low: 1, info: 0 },
    durationMs: 138_000,
    startedAt: "2026-12-10T09:14:00.000Z",
  },
  {
    id: "sample-2",
    kind: "demo",
    label: "Sample · Checkout flow",
    targetUrl: `${SAMPLE_TARGET}cart`,
    pages: 3,
    findings: 2,
    confirmed: 2,
    suspected: 0,
    urgent: 1,
    bySeverity: { critical: 0, high: 1, medium: 1, low: 0, info: 0 },
    durationMs: 74_000,
    startedAt: "2026-12-09T16:41:00.000Z",
  },
];

/**
 * One complete sample run, shaped exactly like a stored `ScanRun`.
 *
 * The results page renders it with the same components it uses for a real run,
 * which is what keeps demo mode from drifting into a separate, prettier UI. It
 * is only ever reached through `/results` without a `run` parameter, and it is
 * labelled as sample data everywhere it appears.
 */
export const SAMPLE_RUN: ScanRun = {
  id: "sample",
  kind: "demo",
  label: "Sample · Northstar storefront",
  targetUrl: SAMPLE_TARGET,
  startedAt: "2026-12-10T09:14:00.000Z",
  durationMs: 138_000,
  crawl: SAMPLE_CRAWL,
  screenshot: null,
  suite: SAMPLE_SUITE,
  replay: null,
  simulation: null,
  fixture: null,
  demoRequest: null,
};
