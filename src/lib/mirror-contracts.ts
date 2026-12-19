/**
 * Typed contracts for MIRROR's FastAPI backend.
 *
 * These Zod schemas are transcribed field-for-field from the backend Pydantic
 * models — `backend/app/models.py`, `backend/app/detection/models.py`,
 * `backend/app/regression/models.py`, `backend/app/regression/api.py`,
 * `backend/app/personas/models.py` and `backend/app/demo/api.py` — rather than
 * guessed. They are used on the server to validate every response *before* it
 * reaches the UI, so a contract drift surfaces as a clear error instead of a
 * silent `undefined` in a component.
 *
 * Unknown extra keys are dropped (Zod's default), so an additive backend change
 * never breaks the UI.
 */

import { z } from "zod";

/* ------------------------------------------------------------------ *
 * Errors
 * ------------------------------------------------------------------ */

export const apiErrorSchema = z.object({ detail: z.string() });

/* ------------------------------------------------------------------ *
 * Health
 * ------------------------------------------------------------------ */

export const healthSchema = z.object({ status: z.literal("ok") });

/* ------------------------------------------------------------------ *
 * Page observation and single-page scan
 * ------------------------------------------------------------------ */

export const failedRequestSchema = z.object({
  url: z.string(),
  method: z.string(),
  status_code: z.number().int().nullable().default(null),
  error: z.string(),
});

export const pageObservationSchema = z.object({
  url: z.string(),
  title: z.string(),
  status_code: z.number().int(),
  internal_links: z.array(z.string()),
  javascript_errors: z.array(z.string()),
  failed_requests: z.array(failedRequestSchema),
  load_duration_ms: z.number().int().nonnegative(),
});

export const scanResultSchema = pageObservationSchema.extend({
  screenshot_base64: z.string(),
});

/* ------------------------------------------------------------------ *
 * Navigation graph and crawl
 * ------------------------------------------------------------------ */

export const nodeStateSchema = z.enum([
  "discovered",
  "scanned",
  "failed",
  "blocked",
  "limited",
]);

export const graphNodeSchema = z.object({
  url: z.string(),
  depth: z.number().int(),
  state: nodeStateSchema,
  status_code: z.number().int().nullable().default(null),
});

export const graphEdgeSchema = z.object({ source: z.string(), target: z.string() });

export const navigationGraphSchema = z.object({
  nodes: z.array(graphNodeSchema),
  edges: z.array(graphEdgeSchema),
});

export const findingKindSchema = z.enum([
  "broken_link",
  "http_error",
  "javascript_error",
  "network_error",
  "blocked_request",
  "interaction",
  "accessibility",
  "layout",
  "loading",
]);

export const crawlFindingSchema = z.object({
  kind: findingKindSchema,
  url: z.string(),
  message: z.string(),
  status_code: z.number().int().nullable().default(null),
  path: z.array(z.string()),
});

export const crawlLimitSchema = z.enum(["max_depth", "max_pages", "requests", "bytes"]);

/* ------------------------------------------------------------------ *
 * Detection engine (Phase 4)
 * ------------------------------------------------------------------ */

export const bugCategorySchema = z.enum([
  "broken_link",
  "http_error",
  "javascript_exception",
  "network_failure",
  "overlapping_elements",
  "obstructed_control",
  "mobile_overflow",
  "missing_accessible_name",
  "keyboard_navigation",
  "invisible_focus",
  "form_validation",
  "stuck_loading",
  "slow_loading",
  "interrupted_journey",
  "repeated_interaction",
]);

export const severitySchema = z.enum(["critical", "high", "medium", "low", "info"]);
export const confidenceSchema = z.enum(["high", "medium", "low"]);
export const verificationSchema = z.enum(["confirmed", "suspected", "inconclusive", "policy_blocked"]);

export const evidenceSchema = z.object({
  kind: z.string(),
  summary: z.string(),
  data: z.record(z.string(), z.unknown()).default({}),
});

export const reproductionStepSchema = z.object({
  index: z.number().int(),
  action: z.string(),
  expected: z.string().nullable().default(null),
  actual: z.string().nullable().default(null),
});

export const bugFindingSchema = z.object({
  fingerprint: z.string(),
  title: z.string(),
  description: z.string(),
  category: bugCategorySchema,
  severity: severitySchema,
  confidence: confidenceSchema,
  verification: verificationSchema,
  url: z.string(),
  persona: z.string(),
  device: z.string().default("desktop"),
  viewport: z.record(z.string(), z.number().int()).default({}),
  expected: z.string().nullable().default(null),
  actual: z.string().nullable().default(null),
  repro_steps: z.array(reproductionStepSchema).default([]),
  evidence: z.array(evidenceSchema).default([]),
  observations: z.array(z.string()).default([]),
  remediation: z.string().default(""),
  personas: z.array(z.string()).default([]),
  locations: z.array(z.string()).default([]),
  occurrences: z.number().int().default(1),
});

export const crawlResultSchema = z.object({
  start_url: z.string(),
  graph: navigationGraphSchema,
  pages: z.array(pageObservationSchema),
  findings: z.array(crawlFindingSchema),
  limits_reached: z.array(crawlLimitSchema),
  requests_used: z.number().int().nonnegative(),
  response_bytes: z.number().int().nonnegative(),
  bugs: z.array(bugFindingSchema).default([]),
});

/* ------------------------------------------------------------------ *
 * Regression generation (Phase 5)
 * ------------------------------------------------------------------ */

export const locatorStrategySchema = z.enum([
  "test_id",
  "role_name",
  "label",
  "element_id",
  "css",
]);

export const locatorSchema = z.object({
  strategy: locatorStrategySchema,
  value: z.string(),
  name: z.string().default(""),
  unique: z.boolean().nullable().default(null),
  note: z.string().default(""),
});

export const actionKindSchema = z.enum([
  "goto",
  "click",
  "fill",
  "press",
  "wait_for",
  "set_viewport",
]);

export const assertionKindSchema = z.enum([
  "response_ok",
  "no_failed_requests",
  "no_console_errors",
  "locator_visible",
  "locator_clickable",
  "locator_has_accessible_name",
  "locator_keyboard_focusable",
  "field_rejects_empty",
  "no_horizontal_overflow",
  "no_duplicate_requests",
  "page_url_matches",
]);

export const regressionActionSchema = z.object({
  kind: actionKindSchema,
  locator: locatorSchema.nullable().default(null),
  url: z.string().default(""),
  value: z.string().default(""),
  state: z.string().default(""),
  timeout_ms: z.number().int().default(5000),
  description: z.string().default(""),
});

export const regressionAssertionSchema = z.object({
  kind: assertionKindSchema,
  locator: locatorSchema.nullable().default(null),
  expected: z.string().default(""),
  description: z.string().default(""),
  match: z.string().default(""),
  max_overflow_px: z.number().int().default(0),
});

export const generationStatusSchema = z.enum(["generated", "unsupported"]);
export const replayStatusSchema = z.enum([
  "not_run",
  "passed",
  "failed",
  "unsupported",
  "inconclusive",
  "error",
]);
export const replayOutcomeSchema = z.enum([
  "passed",
  "failed",
  "unsupported",
  "inconclusive",
]);

export const generatedTestSchema = z.object({
  test_id: z.string(),
  bug_fingerprint: z.string(),
  category: bugCategorySchema,
  severity: severitySchema,
  confidence: confidenceSchema,
  verification: verificationSchema,
  title: z.string(),
  description: z.string(),
  target_url: z.string(),
  preconditions: z.array(z.string()).default([]),
  viewport: z.record(z.string(), z.number().int()).default({}),
  device: z.string().default("desktop"),
  persona: z.string().default("crawler"),
  locators: z.array(locatorSchema).default([]),
  actions: z.array(regressionActionSchema).default([]),
  assertions: z.array(regressionAssertionSchema).default([]),
  playwright_source: z.string().default(""),
  generation_status: generationStatusSchema.default("generated"),
  replay_status: replayStatusSchema.default("not_run"),
  execution_duration_ms: z.number().int().nullable().default(null),
  failure_evidence: z.array(z.string()).default([]),
  unsupported_conditions: z.array(z.string()).default([]),
  notes: z.array(z.string()).default([]),
});

export const replayResultSchema = z.object({
  test_id: z.string(),
  target_url: z.string(),
  outcome: replayOutcomeSchema,
  duration_ms: z.number().int().nonnegative(),
  assertions_run: z.number().int().nonnegative().default(0),
  assertions_passed: z.number().int().nonnegative().default(0),
  failed_assertion: z.string().default(""),
  message: z.string().default(""),
  evidence: z.array(z.string()).default([]),
  console_errors: z.array(z.string()).default([]),
  failed_requests: z.array(z.string()).default([]),
  locator_matches: z.record(z.string(), z.number().int()).default({}),
});

export const regressionSuiteSchema = z.object({
  target_url: z.string().default(""),
  tests: z.array(generatedTestSchema).default([]),
  generated: z.number().int().nonnegative().default(0),
  unsupported: z.number().int().nonnegative().default(0),
  duration_ms: z.number().int().nonnegative().default(0),
  playwright_source: z.string().default(""),
  unsupported_json: z.string().default(""),
});

/* ------------------------------------------------------------------ *
 * Persona simulation (Phase 3)
 * ------------------------------------------------------------------ */

export const personaNameSchema = z.enum([
  "normal",
  "impatient",
  "confused",
  "keyboard",
  "mobile",
  "slow_network",
]);

export const checkSchema = z.object({
  name: z.string(),
  expected: z.string(),
  actual: z.string(),
  passed: z.boolean(),
});

export const simulationActionSchema = z.object({
  step: z.number().int(),
  url: z.string(),
  kind: z.string(),
  target: z.string(),
  value: z.string().nullable().default(null),
  checks: z.array(checkSchema).default([]),
});

export const simulationVisitSchema = z.object({
  observation: pageObservationSchema,
  mode: z.enum(["reviewed_fixture", "inspection_only"]),
  viewport: z.record(z.string(), z.number().int()).default({}),
  controls: z.array(z.unknown()).default([]),
  screenshot_base64: z.string().default(""),
});

export const simulationResultSchema = z.object({
  persona: personaNameSchema,
  seed: z.number().int(),
  max_actions: z.number().int(),
  latency_ms: z.number().int().nonnegative(),
  pages: z.array(simulationVisitSchema).default([]),
  actions: z.array(simulationActionSchema).default([]),
  findings: z.array(crawlFindingSchema).default([]),
  bugs: z.array(bugFindingSchema).default([]),
  limits_reached: z.array(z.string()).default([]),
  requests_used: z.number().int().nonnegative().default(0),
  response_bytes: z.number().int().nonnegative().default(0),
});

/* ------------------------------------------------------------------ *
 * Demonstration surface (Phase 6)
 * ------------------------------------------------------------------ */

export const demoFixtureNameSchema = z.enum(["buggy", "corrected"]);

export const demoCaseSchema = z.object({
  name: z.string(),
  description: z.string().default(""),
  path: z.string(),
  device: z.string().default("desktop"),
  reproduce: z.array(z.string()).default([]),
});

export const demoFixtureListSchema = z.object({
  fixtures: z.array(demoFixtureNameSchema),
  cases: z.array(demoCaseSchema),
});

export const demoScanResultSchema = z.object({
  suite: regressionSuiteSchema.nullish(),
  fixture: demoFixtureNameSchema,
  crawl: crawlResultSchema,
  screenshot_base64: z.string().default(""),
  duration_ms: z.number().int().nonnegative(),
});

export const demoRegressionResultSchema = z.object({
  fixture: demoFixtureNameSchema,
  start_url: z.string(),
  bugs: z.array(bugFindingSchema).default([]),
  suite: regressionSuiteSchema,
  duration_ms: z.number().int().nonnegative(),
});

export const demoReplayEntrySchema = z.object({
  test: generatedTestSchema,
  buggy: replayResultSchema,
  corrected: replayResultSchema,
});

export const demoReplayResultSchema = z.object({
  target_url: z.string().default(""),
  generated: z.number().int().nonnegative().default(0),
  unsupported: z.number().int().nonnegative().default(0),
  entries: z.array(demoReplayEntrySchema).default([]),
  duration_ms: z.number().int().nonnegative(),
});

/* ------------------------------------------------------------------ *
 * Inferred types
 * ------------------------------------------------------------------ */

export type Health = z.infer<typeof healthSchema>;
export type FailedRequest = z.infer<typeof failedRequestSchema>;
export type PageObservation = z.infer<typeof pageObservationSchema>;
export type ScanResult = z.infer<typeof scanResultSchema>;
export type NodeState = z.infer<typeof nodeStateSchema>;
export type GraphNode = z.infer<typeof graphNodeSchema>;
export type GraphEdge = z.infer<typeof graphEdgeSchema>;
export type NavigationGraph = z.infer<typeof navigationGraphSchema>;
export type FindingKind = z.infer<typeof findingKindSchema>;
export type CrawlFinding = z.infer<typeof crawlFindingSchema>;
export type CrawlLimit = z.infer<typeof crawlLimitSchema>;
export type BugCategory = z.infer<typeof bugCategorySchema>;
export type Severity = z.infer<typeof severitySchema>;
export type Confidence = z.infer<typeof confidenceSchema>;
export type Verification = z.infer<typeof verificationSchema>;
export type Evidence = z.infer<typeof evidenceSchema>;
export type ReproductionStep = z.infer<typeof reproductionStepSchema>;
export type BugFinding = z.infer<typeof bugFindingSchema>;
export type CrawlResult = z.infer<typeof crawlResultSchema>;
export type Locator = z.infer<typeof locatorSchema>;
export type ActionKind = z.infer<typeof actionKindSchema>;
export type AssertionKind = z.infer<typeof assertionKindSchema>;
export type GenerationStatus = z.infer<typeof generationStatusSchema>;
export type ReplayStatus = z.infer<typeof replayStatusSchema>;
export type ReplayOutcome = z.infer<typeof replayOutcomeSchema>;
export type GeneratedTest = z.infer<typeof generatedTestSchema>;
export type ReplayResult = z.infer<typeof replayResultSchema>;
export type RegressionSuite = z.infer<typeof regressionSuiteSchema>;
export type PersonaName = z.infer<typeof personaNameSchema>;
export type SimulationAction = z.infer<typeof simulationActionSchema>;
export type SimulationResult = z.infer<typeof simulationResultSchema>;
export type DemoFixtureName = z.infer<typeof demoFixtureNameSchema>;
export type DemoCase = z.infer<typeof demoCaseSchema>;
export type DemoFixtureList = z.infer<typeof demoFixtureListSchema>;
export type DemoScanResult = z.infer<typeof demoScanResultSchema>;
export type DemoRegressionResult = z.infer<typeof demoRegressionResultSchema>;
export type DemoReplayEntry = z.infer<typeof demoReplayEntrySchema>;
export type DemoReplayResult = z.infer<typeof demoReplayResultSchema>;

/** Backend bounds, mirrored from `backend/app/models.py`. */
export const MAX_DEPTH = 4;
export const MAX_PAGES = 20;
export const MAX_URL_LENGTH = 2048;
