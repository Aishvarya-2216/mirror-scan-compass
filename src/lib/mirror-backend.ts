/**
 * Server-side adapter for MIRROR's local FastAPI backend.
 *
 * Everything in this module runs inside the TanStack Start server runtime — it
 * is *never* reached from the browser and it never receives a caller-supplied
 * destination. It exists because the backend deliberately refuses browser
 * submissions and remote clients:
 *
 *   * the backend rejects any POST that carries an `Origin` header,
 *   * it rejects any request whose TCP client address is not loopback,
 *   * it requires a `Host` header of `127.0.0.1`/`localhost`/`[::1]`.
 *
 * A browser fetch to `http://127.0.0.1:8000` inevitably carries both an `Origin`
 * and the page's own `Host`, so it can never satisfy those rules. Instead the
 * UI calls a server function (`src/lib/mirror-api.ts`), and that server function
 * calls `request()` below. The request is built from scratch here: no client
 * header is ever forwarded, the destination comes from one fixed configured
 * origin, and every response is validated against the Zod contracts in
 * `mirror-contracts.ts` before a single byte reaches a component.
 *
 * This module intentionally imports nothing from `node:*` so the client bundle
 * stays buildable even though the code is dead there.
 */

import {
  apiErrorSchema,
  pageObservationSchema,
  navigationGraphSchema,
  bugFindingSchema,
  crawlResultSchema,
  demoFixtureListSchema,
  demoRegressionResultSchema,
  demoReplayResultSchema,
  demoScanResultSchema,
  healthSchema,
  regressionSuiteSchema,
  scanResultSchema,
  simulationResultSchema,
  MAX_DEPTH,
  MAX_PAGES,
  MAX_URL_LENGTH,
  type CrawlResult,
  type DemoFixtureList,
  type DemoRegressionResult,
  type DemoReplayResult,
  type DemoScanResult,
  type Health,
  type RegressionSuite,
  type ScanResult,
  type SimulationResult,
} from "./mirror-contracts";
import { z } from "zod";

/* ------------------------------------------------------------------ *
 * Result types
 * ------------------------------------------------------------------ */

/**
 * How a call failed. The UI turns these into specific copy, so a failure is
 * always explained in terms of what actually happened rather than a generic
 * "something went wrong".
 */
export type ApiFailureKind =
  | "offline" // the backend could not be reached at all
  | "timeout" // the backend (or the deadline we set) gave up
  | "cancelled" // the caller aborted
  | "rejected" // the backend refused this request by policy
  | "invalid" // bad input, or a response that did not match the contract
  | "busy" // a request limit was hit
  | "error"; // the backend reported an internal failure

export interface ApiError {
  kind: ApiFailureKind;
  /** HTTP status, or 0 when the request never completed. */
  status: number;
  message: string;
}

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: ApiError };

function fail(kind: ApiFailureKind, status: number, message: string): ApiResult<never> {
  return { ok: false, error: { kind, status, message } };
}

/* ------------------------------------------------------------------ *
 * Configuration — one fixed destination, resolved from the environment
 * ------------------------------------------------------------------ */

/** The only destination this adapter will ever talk to, unless overridden. */
export const DEFAULT_BACKEND_ORIGIN = "http://127.0.0.1:8000";

/** Env var holding the backend origin. Server-only; never sent to the client. */
export const BACKEND_ORIGIN_ENV = "MIRROR_BACKEND_URL";

/**
 * Env var holding the origins a *live* scan may target, comma separated. It is
 * deliberately empty by default: an unconfigured deployment can drive the
 * reviewed demonstration fixtures but cannot point the scanner at the internet.
 */
export const ALLOWED_ORIGINS_ENV = "MIRROR_ALLOWED_ORIGINS";

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);

function readEnv(name: string): string | undefined {
  // `globalThis.process` keeps this file safe to evaluate in a browser bundle.
  const proc = (globalThis as { process?: { env?: Record<string, string | undefined> } })
    .process;
  return proc?.env?.[name];
}

/**
 * Normalise a configured value into a bare `scheme://host:port` origin.
 * Returns `null` for anything that is not an absolute http(s) origin, which is
 * how a malformed configuration fails closed instead of hitting the network.
 */
export function normalizeOrigin(value: string | null | undefined): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
  if (parsed.username || parsed.password) return null;
  if (parsed.pathname !== "/" || parsed.search || parsed.hash) return null;
  if (!parsed.hostname) return null;
  const port = parsed.port ? `:${parsed.port}` : "";
  return `${parsed.protocol}//${parsed.hostname}${port}`;
}

/**
 * Resolve the configured backend origin, or `null` when it is invalid.
 *
 * Only loopback destinations are accepted. That keeps the guarantee "the
 * scanner is only reachable from this machine" true at the adapter layer too,
 * so a misconfigured env var cannot turn MIRROR into an open relay.
 */
export function resolveBackendOrigin(raw: string | null | undefined = readEnv(BACKEND_ORIGIN_ENV)): string | null {
  const configured = raw === undefined || raw === null || raw.trim() === "" ? DEFAULT_BACKEND_ORIGIN : raw;
  const origin = normalizeOrigin(configured);
  if (!origin) return null;
  const host = new URL(origin).hostname.toLowerCase();
  if (!LOOPBACK_HOSTS.has(host)) return null;
  return origin;
}

/** The explicitly approved live-scan origins (empty unless configured). */
export function allowedTargetOrigins(raw: string | null | undefined = readEnv(ALLOWED_ORIGINS_ENV)): string[] {
  if (typeof raw !== "string") return [];
  const origins = raw
    .split(",")
    .map((entry) => normalizeOrigin(entry))
    .filter((entry): entry is string => entry !== null);
  return Array.from(new Set(origins));
}

export interface TargetDecision {
  allowed: boolean;
  origin: string;
  reason?: string;
}

/**
 * Decide whether a requested URL may be scanned live.
 *
 * This is the adapter-side half of the allowlist. The backend enforces its own
 * list independently (and will still answer 403 for an unapproved origin), so
 * this is defence in depth — never the only check.
 */
export function targetDecision(url: string, allowed: readonly string[] = allowedTargetOrigins()): TargetDecision {
  if (url.length > MAX_URL_LENGTH) {
    return { allowed: false, origin: "", reason: "That URL is longer than the scanner accepts." };
  }
  let origin: string;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return { allowed: false, origin: "", reason: "Only http and https websites can be scanned." };
    }
    if (parsed.username || parsed.password || /[\x00-\x20\\\x7f]/.test(url)) {
      return { allowed: false, origin: "", reason: "Use a URL without credentials, whitespace or backslashes." };
    }
    origin = `${parsed.protocol}//${parsed.hostname}${parsed.port ? `:${parsed.port}` : ""}`;
  } catch {
    return { allowed: false, origin: "", reason: "That is not a valid website address." };
  }
  if (allowed.length === 0 || !allowed.includes(origin)) {
    return {
      allowed: false,
      origin,
      reason: "This environment has no approved live target. Use the reviewed demonstration fixtures.",
    };
  }
  return { allowed: true, origin };
}

/* ------------------------------------------------------------------ *
 * Deadlines and request limiting
 * ------------------------------------------------------------------ */

const LIVE_TIMEOUT_MS = 20_000; // backend aborts a live scan after 15s
const DYNAMIC_RENDER_DEFAULT_MS = 4500;

// The scanner reserves cleanup within its deadline. Keep an additional 5s on
// the web hop for transmitting and parsing the evidence, including partial reports.
function dynamicInspectionTimeout({ render_wait_ms = DYNAMIC_RENDER_DEFAULT_MS, max_pages = 3,
  max_depth = 1, check_accessibility = false, continuation_pages = 0, staging_confirmed = false }: DynamicInspectionInput) {
  const renderExtra = Math.max(0, render_wait_ms - DYNAMIC_RENDER_DEFAULT_MS);
  const totalPages = Math.min(8, max_pages + (staging_confirmed ? 0 : continuation_pages));
  const routeExtra = max_depth > 0 ? 2500 * (totalPages - 1) : 0;
  return LIVE_TIMEOUT_MS + renderExtra + routeExtra + (check_accessibility ? 4000 : 0);
}
const DEMO_TIMEOUT_MS = 100_000; // backend allows a demonstration 180s
const DEMO_REPLAY_TIMEOUT_MS = 210_000; // a replay drives several browser runs
const STATUS_TIMEOUT_MS = 5_000;
/** Matches the backend's `SCANS_PER_MINUTE`, so the UI fails fast instead. */
const LIVE_SCANS_PER_MINUTE = 5;
const MAX_LIVE_BODY_BYTES = 4096;

interface LinkedSignal {
  signal: AbortSignal;
  cleanup: () => void;
  timedOut: () => boolean;
}

/**
 * Combine one optional caller signal with our own deadline without relying on
 * `AbortSignal.any`/`AbortSignal.timeout`, which are not available in every
 * runtime this module is executed in (vitest's jsdom, for instance).
 */
export function linkedSignal(caller: AbortSignal | undefined, timeoutMs: number): LinkedSignal {
  const controller = new AbortController();
  let timedOut = false;
  let released = false;

  const release = () => {
    released = true;
    clearTimeout(timer);
    caller?.removeEventListener("abort", forward);
  };
  const forward = () => controller.abort();
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  if (caller) {
    if (caller.aborted) controller.abort();
    else caller.addEventListener("abort", forward);
  }
  if (controller.signal.aborted) release();

  return {
    signal: controller.signal,
    cleanup: () => {
      if (!released) release();
    },
    timedOut: () => timedOut,
  };
}

/**
 * A tiny in-process registry that enforces two rules the specification asks
 * for: no duplicate concurrent work of the same kind, and a bounded number of
 * live scans per minute. It lives on the server, so two browser tabs share it.
 */
export class OperationRegistry {
  private active = new Set<string>();
  private recent: number[] = [];

  constructor(private windowMs = 60_000, private limit = LIVE_SCANS_PER_MINUTE) {}

  /** `true` when the caller may start now; otherwise a reason is returned. */
  acquire(key: string, options: { rateLimited?: boolean; now?: number } = {}): { ok: true } | { ok: false; message: string } {
    if (this.active.has(key)) {
      return { ok: false, message: "That operation is already running. Wait for it to finish." };
    }
    if (options.rateLimited) {
      const now = options.now ?? Date.now();
      this.recent = this.recent.filter((started) => started > now - this.windowMs);
      if (this.recent.length >= this.limit) {
        return { ok: false, message: "Live scan limit reached. Try again in a minute." };
      }
      this.recent.push(now);
    }
    this.active.add(key);
    return { ok: true };
  }

  release(key: string): void {
    this.active.delete(key);
  }

  get busy(): string[] {
    return Array.from(this.active);
  }
}

/** Shared by every server function in this process. */
export const REGISTRY = new OperationRegistry();

/* ------------------------------------------------------------------ *
 * Request plumbing
 * ------------------------------------------------------------------ */

export interface CallOptions {
  signal?: AbortSignal;
  /** Test seam: lets a test observe the exact request that would be sent. */
  fetchImpl?: typeof fetch;
  /** Test seam: override the configured destination. */
  origin?: string | null;
  /** Test seam: override the approved live-scan origins. */
  allowedOrigins?: readonly string[];
}

interface RequestSpec {
  path: string;
  method: "GET" | "POST";
  body?: unknown;
  timeoutMs: number;
  /** Bodies larger than the backend's cap are rejected before they are sent. */
  maxBodyBytes?: number;
}

// Bound decoded data too, even when no Content-Length is supplied.
const MAX_REPORT_BYTES = 16 * 1024 * 1024;

async function readReport(response: Response): Promise<unknown> {
  if (!response.body) return response.json();
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parts: string[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_REPORT_BYTES) {
        await reader.cancel();
        throw new RangeError("Report too large.");
      }
      parts.push(decoder.decode(value, { stream: true }));
    }
    parts.push(decoder.decode());
    return JSON.parse(parts.join(""));
  } finally {
    reader.releaseLock();
  }
}

function bodySize(json: string): number {
  return typeof TextEncoder === "undefined" ? json.length : new TextEncoder().encode(json).length;
}

/**
 * Send exactly one request to the configured backend origin.
 *
 * The header set is built here from nothing: no header from the caller's
 * request is forwarded, so a client cannot spoof `Origin`/`Host`/`Referer` and
 * cannot make the backend consider the call a browser submission.
 */
async function request<T>(
  schema: z.ZodType<T>,
  spec: RequestSpec,
  options: CallOptions = {},
): Promise<ApiResult<T>> {
  const origin = options.origin === undefined ? resolveBackendOrigin() : options.origin;
  if (!origin) {
    return fail("rejected", 0, "The MIRROR scanner is not configured for this environment.");
  }

  const headers: Record<string, string> = { accept: "application/json" };
  if (readEnv("MIRROR_CLOUD") === "1") {
    const token = readEnv("MIRROR_SERVICE_TOKEN");
    if (!token || origin !== "http://127.0.0.1:8765") {
      return fail("rejected", 403, "Private gateway configuration is incomplete.");
    }
    headers["authorization"] = "Bearer " + token;
  }
  let payload: string | undefined;
  if (spec.method === "POST") {
    payload = JSON.stringify(spec.body ?? {});
    const size = bodySize(payload);
    if (size > (spec.maxBodyBytes ?? MAX_LIVE_BODY_BYTES)) {
      return fail("invalid", 413, "The scan request is larger than the scanner accepts.");
    }
    headers["content-type"] = "application/json";
  }

  const linked = linkedSignal(options.signal, spec.timeoutMs);
  const doFetch = options.fetchImpl ?? fetch;
  let response: Response | undefined;
  let json: unknown;
  try {
    response = await doFetch(`${origin}${spec.path}`, {
      method: spec.method,
      headers,
      ...(payload === undefined ? {} : { body: payload }),
      signal: linked.signal,
      // Never follow a redirect off the fixed destination.
      redirect: "error",
      cache: "no-store",
    });
    json = await readReport(response).catch((error: unknown) => {
      if (response?.ok) throw error;
      return null;
    });
    linked.signal.throwIfAborted();
  } catch {
    if (linked.timedOut()) {
      return fail("timeout", 504, "The scanner did not respond in time.");
    }
    if (options.signal?.aborted) {
      return fail("cancelled", 499, "The request was cancelled.");
    }
    if (response) {
      return fail("invalid", response.status, "The scanner returned a response MIRROR could not read.");
    }
    if (readEnv("MIRROR_CLOUD") === "1") {
      return fail("offline", 0, "The private scanner is starting or unavailable. Wait a moment and refresh.");
    }
    return fail("offline", 0, "The MIRROR backend is unreachable. Start it on 127.0.0.1:8000.");
  } finally {
    linked.cleanup();
  }

  if (!response.ok) {
    const parsed = apiErrorSchema.safeParse(json);
    const detail = parsed.success ? parsed.data.detail : "";
    const status = response.status;
    const kind: ApiFailureKind =
      status === 429 ? "busy" : status === 403 ? "rejected" : status === 504 ? "timeout" : status >= 500 ? "error" : "invalid";
    return fail(kind, status, detail || `The scanner refused the request (HTTP ${status}).`);
  }

  const parsed = schema.safeParse(json);
  if (!parsed.success) {
    // Deliberately terse: never echo backend internals into the UI.
    return fail("invalid", response.status, "The scanner returned an unexpected response shape.");
  }
  return { ok: true, data: parsed.data };
}

/** Run `task` under the shared registry so duplicates and bursts are refused. */
async function guarded<T>(
  key: string,
  options: CallOptions,
  rateLimited: boolean,
  task: () => Promise<ApiResult<T>>,
): Promise<ApiResult<T>> {
  const slot = REGISTRY.acquire(key, { rateLimited });
  if (!slot.ok) return fail("busy", 429, slot.message);
  try {
    return await task();
  } finally {
    REGISTRY.release(key);
  }
}

/* ------------------------------------------------------------------ *
 * Input contracts (mirrored from the backend's Pydantic request models)
 * ------------------------------------------------------------------ */

const urlField = z.string().min(1).max(MAX_URL_LENGTH);
const permissionField = z.literal(true);
const depthField = z.number().int().min(0).max(MAX_DEPTH);
const pagesField = z.number().int().min(1).max(MAX_PAGES);

/** `ScanRequest` — extra keys are forbidden by the backend, so we send none. */
export const liveScanRequestSchema = z.strictObject({
  url: urlField,
  permission_confirmed: permissionField,
});

/** `CrawlRequest` and `RegressionRequest`. */
export const liveCrawlRequestSchema = z.strictObject({
  include_regression: z.boolean().optional(),
  url: urlField,
  permission_confirmed: permissionField,
  max_depth: depthField,
  max_pages: pagesField,
});

/** `SimulationRequest`. */
export const liveSimulateRequestSchema = z.strictObject({
  url: urlField,
  permission_confirmed: permissionField,
  persona: z.enum(["normal", "impatient", "confused", "keyboard", "mobile", "slow_network"]),
  seed: z.number().int().min(0).max(2 ** 32 - 1),
  max_actions: z.number().int().min(1).max(20),
});

/** `DemoRunRequest` — no host, no origin, only a reviewed path. */
export const demoPersonaSchema = liveSimulateRequestSchema.pick({ persona: true });
export const demoRunRequestSchema = z.strictObject({
  include_regression: z.boolean().optional(),
  fixture: z.enum(["buggy", "corrected"]),
  path: z
    .string()
    .regex(/^\/[A-Za-z0-9._/-]*$/, "A reviewed fixture path starts with '/'.")
    .refine((value) => !value.includes(".."), "A reviewed fixture path cannot traverse upwards."),
  max_depth: depthField,
  max_pages: pagesField,
  include_screenshot: z.boolean(),
});

export type LiveScanRequest = z.infer<typeof liveScanRequestSchema>;
export type LiveCrawlRequest = z.infer<typeof liveCrawlRequestSchema>;
export type LiveSimulateRequest = z.infer<typeof liveSimulateRequestSchema>;
export type DemoRunRequest = z.infer<typeof demoRunRequestSchema>;

/* ------------------------------------------------------------------ *
 * Scanner configuration
 * ------------------------------------------------------------------ */

/**
 * What the UI is allowed to know about this deployment.
 *
 * It is deliberately not "here is the backend's address": the backend origin
 * stays server-side, so a client cannot learn (or redirect traffic to) where
 * the scanner lives. What it does report is whether live testing is possible at
 * all, which approved targets the operator configured, and the limits the
 * backend will enforce — all of which the scan page must state truthfully.
 */
export interface ScannerConfig {
  managed?: boolean;
  /** False when the configured backend origin is missing or not loopback. */
  backendConfigured: boolean;
  /** True only when a backend origin *and* at least one approved target exist. */
  liveEnabled: boolean;
  /** The approved live-scan origins, as configured for this deployment. */
  approvedTargets: string[];
  limits: { maxDepth: number; maxPages: number; maxUrlLength: number };
}

/** A local computation — no network call, so it can never leak a probe. */
export function scannerConfig(options: Pick<CallOptions, "origin" | "allowedOrigins"> = {}): ApiResult<ScannerConfig> {
  const origin = options.origin === undefined ? resolveBackendOrigin() : options.origin;
  const approved = options.allowedOrigins ?? allowedTargetOrigins();
  return {
    ok: true,
    data: {
      ...(readEnv("MIRROR_CLOUD") === "1" ? { managed: true } : {}),
      backendConfigured: origin !== null,
      liveEnabled: origin !== null && approved.length > 0,
      approvedTargets: Array.from(approved),
      limits: { maxDepth: MAX_DEPTH, maxPages: MAX_PAGES, maxUrlLength: MAX_URL_LENGTH },
    },
  };
}

/* ------------------------------------------------------------------ *
 * Endpoint calls
 * ------------------------------------------------------------------ */

/** `GET /health` — the backend's own liveness answer. */
export async function health(options: CallOptions = {}): Promise<ApiResult<Health>> {
  return request(healthSchema, { path: "/health", method: "GET", timeoutMs: STATUS_TIMEOUT_MS }, options);
}

/** `GET /api/v1/demo/fixtures` — which reviewed cases the demo supports. */
export async function demoFixtures(options: CallOptions = {}): Promise<ApiResult<DemoFixtureList>> {
  return request(
    demoFixtureListSchema,
    { path: "/api/v1/demo/fixtures", method: "GET", timeoutMs: STATUS_TIMEOUT_MS },
    options,
  );
}

/** `POST /api/v1/demo/scan` — crawl a reviewed fixture tree for real. */
export async function demoScan(input: DemoRunRequest, options: CallOptions = {}): Promise<ApiResult<DemoScanResult>> {
  return guarded("demo", options, false, () =>
    request(
      demoScanResultSchema,
      { path: "/api/v1/demo/scan", method: "POST", body: input, timeoutMs: DEMO_TIMEOUT_MS },
      options,
    ),
  );
}

/** `POST /api/v1/demo/regression` — generate tests from a reviewed fixture bug. */
export async function demoPersona(input: z.infer<typeof demoPersonaSchema>, options: CallOptions = {}) {
  return guarded("demo", options, false, () =>
    request(simulationResultSchema, { path: "/api/v1/demo/simulate", method: "POST", body: input, timeoutMs: LIVE_TIMEOUT_MS }, options),
  );
}

export async function demoRegression(
  input: DemoRunRequest,
  options: CallOptions = {},
): Promise<ApiResult<DemoRegressionResult>> {
  return guarded("demo", options, false, () =>
    request(
      demoRegressionResultSchema,
      { path: "/api/v1/demo/regression", method: "POST", body: input, timeoutMs: DEMO_TIMEOUT_MS },
      options,
    ),
  );
}

/** `POST /api/v1/demo/replay` — replay every generated test on both trees. */
export async function demoReplay(
  input: DemoRunRequest,
  options: CallOptions = {},
): Promise<ApiResult<DemoReplayResult>> {
  return guarded("demo", options, false, () =>
    request(
      demoReplayResultSchema,
      { path: "/api/v1/demo/replay", method: "POST", body: input, timeoutMs: DEMO_REPLAY_TIMEOUT_MS },
      options,
    ),
  );
}

/** `POST /api/v1/scan` — one page, one screenshot. */
export async function liveScan(input: LiveScanRequest, options: CallOptions = {}): Promise<ApiResult<ScanResult>> {
  const decision = targetDecision(input.url, allowedFor(options));
  if (!decision.allowed) return fail("rejected", 403, decision.reason ?? "Target not approved.");
  return guarded("live-scan", options, true, () =>
    request(scanResultSchema, { path: "/api/v1/scan", method: "POST", body: input, timeoutMs: LIVE_TIMEOUT_MS }, options),
  );
}

/** `POST /api/v1/crawl` — bounded BFS over an approved origin. */
export async function liveCrawl(input: LiveCrawlRequest, options: CallOptions = {}): Promise<ApiResult<CrawlResult & { suite?: RegressionSuite | undefined }>> {
  const decision = targetDecision(input.url, allowedFor(options));
  if (!decision.allowed) return fail("rejected", 403, decision.reason ?? "Target not approved.");
  return guarded("live-scan", options, true, () =>
    request(crawlResultSchema.extend({ suite: regressionSuiteSchema.optional() }), { path: "/api/v1/crawl", method: "POST", body: input, timeoutMs: LIVE_TIMEOUT_MS }, options),
  );
}

/** `POST /api/v1/regression` — crawl, then generate regression tests offline. */
export async function liveRegression(
  input: LiveCrawlRequest,
  options: CallOptions = {},
): Promise<ApiResult<RegressionSuite>> {
  const decision = targetDecision(input.url, allowedFor(options));
  if (!decision.allowed) return fail("rejected", 403, decision.reason ?? "Target not approved.");
  return guarded("live-scan", options, true, () =>
    request(
      regressionSuiteSchema,
      { path: "/api/v1/regression", method: "POST", body: input, timeoutMs: LIVE_TIMEOUT_MS },
      options,
    ),
  );
}

/** `POST /api/v1/simulate` — drive one persona through an approved origin. */
export async function liveSimulate(
  input: LiveSimulateRequest,
  options: CallOptions = {},
): Promise<ApiResult<SimulationResult>> {
  const decision = targetDecision(input.url, allowedFor(options));
  if (!decision.allowed) return fail("rejected", 403, decision.reason ?? "Target not approved.");
  return guarded("live-scan", options, true, () =>
    request(
      simulationResultSchema,
      { path: "/api/v1/simulate", method: "POST", body: input, timeoutMs: LIVE_TIMEOUT_MS },
      options,
    ),
  );
}

function allowedFor(options: CallOptions): readonly string[] {
  return options.allowedOrigins ?? allowedTargetOrigins();
}

// Cloud handlers accept a registration ID only. The backend chooses the URL.
const sitesSchema = z.array(z.object({
  id: z.string().regex(/^[0-9a-f]{32}$/),
  origin: z.string(),
  owner: z.string(),
  status: z.enum(["pending", "approved", "expired", "disabled"]),
  expires_at: z.string().nullable(),
}));
export type ManagedSite = z.infer<typeof sitesSchema>[number];

const inspectionAccessibilitySchema = z.object({
    status: z.enum(["complete", "unsupported", "inconclusive"]), rules_checked: z.number(),
    violations: z.array(z.object({ rule: z.string(), impact: z.string().nullable(), elements: z.array(z.string()) })),
    manual_review: z.array(z.string()), reason: z.string().nullable(),
  }).nullable().optional();

const renderingDispositionSchema = z.enum(["rendered", "authentication_required", "policy_restricted", "incomplete"]).optional();

const resourceEvidenceSchema = z.object({
  resource_type: z.string(), method: z.string(), url: z.string(), reason: z.string(), count: z.number(),
  kind: z.enum(["approval_required", "policy_restricted", "scanner_limit", "target_defect",
    "target_access_restricted", "transport_failure", "non_passive_method"]),
});
const browserModeSchema = z.enum(["passive", "real_browser", "authenticated"]);
const inspectionSchema = z.object({
  page: pageObservationSchema,
  graph: navigationGraphSchema,
  mobile: z.boolean(),
  suite: regressionSuiteSchema.nullable(),
  portable_specs: z.array(z.string()).optional(),
  combined_portable_spec: z.string().nullable().optional(),
  screenshot_base64: z.string(),
  screenshot_media_type: z.enum(["image/png", "image/jpeg"]).optional(),
  requests_used: z.number().int(),
  response_bytes: z.number().int(),
  blocked: z.array(z.string()),
  limitations: z.array(z.string()),
  failed_checks: z.array(z.string()).optional(),
  unsupported_checks: z.array(z.string()).optional(),
  approved_dependency_origins: z.array(z.string()).optional(),
  device: z.enum(["desktop", "tablet", "mobile"]).optional(),
  browser_mode: browserModeSchema.optional(),
  reproduction: z.array(z.object({
    finding_id: z.string(), status: z.enum(["reproduced", "not_reproduced", "inconclusive"]),
    reason: z.string(),
  })).optional(),
  accessibility: inspectionAccessibilitySchema,
  resume_token: z.string().nullable().optional(),
  timings: z.array(z.object({
    stage: z.string(), elapsed_ms: z.number().int(), remaining_ms: z.number().int(),
    outcome: z.enum(["ok", "timeout", "cancelled", "error"]),
  })).optional(),
  routes: z.array(z.object({
    url: z.string(), page: pageObservationSchema, screenshot_jpeg: z.string().nullable(),
    accessibility: inspectionAccessibilitySchema,
    requests: z.number().optional(), response_bytes: z.number().optional(),
    rendering: z.object({
      status: z.enum(["settled", "partial", "incomplete"]), reasons: z.array(z.string()),
      disposition: renderingDispositionSchema, content_visible: z.boolean().optional(), resource_evidence: z.array(resourceEvidenceSchema).optional(),
      waited_ms: z.number(),
    }).nullable(),
  })).optional(),
  coverage: z.object({
    visited_pages: z.number(), discovered_pages: z.number(), page_limit: z.number(),
    depth_limit: z.number(), limits: z.array(z.string()),
    settled_pages: z.number().optional(), complete: z.boolean().optional(),
  }).nullable().optional(),
  staging_journey: z.object({
    steps: z.array(z.object({
      role: z.string(), name: z.string(), status: z.enum(["observed", "inconclusive"]),
      url: z.string(), state: z.record(z.string(), z.number()),
    })),
    stopped_by: z.string().nullable(),
  }).nullable().optional(),
  dependency_suggestions: z.array(z.object({ origin: z.string(), resource_types: z.array(z.string()) })).optional(),
  rendering: z.object({
    status: z.enum(["settled", "partial", "incomplete"]),
    disposition: renderingDispositionSchema, content_visible: z.boolean().optional(), resource_evidence: z.array(resourceEvidenceSchema).optional(),
    waited_ms: z.number().int().nonnegative(),
    timed_out: z.boolean().optional(),
    quiet_ms: z.number().int().nonnegative().nullable().optional(),
    dom_content_loaded_ms: z.number().int().nonnegative().nullable().optional(),
    first_contentful_paint_ms: z.number().int().nonnegative().nullable().optional(),
    load_event_ms: z.number().int().nonnegative().nullable(),
    reasons: z.array(z.string()),
  }).nullable().optional(),
  request_limit: z.number().nullable().optional(),
  response_byte_limit: z.number().nullable().optional(),
  intercepted_requests: z.number().nullable().optional(),
  asset_cache_hits: z.number().nullable().optional(),
  findings: z.array(bugFindingSchema),
});
export type Inspection = z.infer<typeof inspectionSchema>;
export const addSiteSchema = z.strictObject({ origin: z.string().min(1).max(260) });
export const siteKeySchema = z.strictObject({ id: z.string().regex(/^[a-f0-9]{32}$/) });

export function listSites(options: CallOptions = {}) {
  return request(sitesSchema, { path: "/api/v1/sites", method: "GET", timeoutMs: STATUS_TIMEOUT_MS }, options);
}

export function addSite(data: z.infer<typeof addSiteSchema>, options: CallOptions = {}) {
  return request(sitesSchema, { path: "/api/v1/sites/add", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data }, options);
}

export function revokeSite(data: z.infer<typeof siteKeySchema>, options: CallOptions = {}) {
  return request(sitesSchema, { path: "/api/v1/sites/revoke", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data }, options);
}

export const inspectionRequestSchema = siteKeySchema.extend({ mobile: z.boolean(), generate_tests: z.boolean() });

export function inspectSite(data: z.infer<typeof inspectionRequestSchema>, options: CallOptions = {}) {
  return guarded("live-scan", options, true, () =>
    request(inspectionSchema, { path: "/api/v1/sites/inspect", method: "POST", timeoutMs: LIVE_TIMEOUT_MS, body: data }, options));
}


export const dynamicWebsiteSchema = z.object({
  id: z.string().regex(/^[0-9a-f]{32}$/),
  canonical_url: z.string(),
  origin: z.string(),
  host: z.string(),
  owner: z.string(),
  verification_status: z.enum(["unverified", "pending", "verified", "expired", "revoked"]),
  permitted_mode: z.enum(["public_passive", "verified_owner", "controlled_fixture"]),
  allowed_scope: z.array(z.string()),
  created_at: z.string(),
  verification_expires_at: z.string().nullable(),
  revoked_at: z.string().nullable(),
  security_decisions: z.array(z.string()),
});
export type DynamicWebsite = z.infer<typeof dynamicWebsiteSchema>;

export const dynamicChallengeSchema = z.object({
  website_id: z.string().regex(/^[0-9a-f]{32}$/),
  host: z.string(),
  method: z.enum(["dns_txt", "well_known"]),
  expected_record: z.string(),
  dns_name: z.string(),
  well_known_url: z.string(),
  expires_at: z.string(),
});
export type DynamicChallenge = z.infer<typeof dynamicChallengeSchema>;

export const dynamicVerifyCompleteSchema = z.object({
  verified: z.boolean(),
  message: z.string(),
  website: dynamicWebsiteSchema,
});

export const dynamicRegisterSchema = z.strictObject({
  url: z.string().min(1).max(2048),
  requested_mode: z.enum(["public_passive", "verified_owner"]).default("public_passive"),
});

export const dynamicVerifyStartSchema = siteKeySchema.extend({
  method: z.enum(["dns_txt", "well_known"]).default("dns_txt"),
});

export function fetchDynamicStatus(options: CallOptions = {}) {
  return request(z.object({ enabled: z.boolean(), ready: z.boolean().optional() }), {
    path: "/api/v1/registry/status", method: "GET", timeoutMs: STATUS_TIMEOUT_MS,
  }, options);
}

export function listDynamicSites(options: CallOptions = {}) {
  return request(z.array(dynamicWebsiteSchema), { path: "/api/v1/registry/websites", method: "GET", timeoutMs: STATUS_TIMEOUT_MS }, options);
}

const scanHistorySchema = z.array(z.object({
  id: z.number().int(), origin: z.string(), completed_at: z.string(),
  device: z.enum(["desktop", "tablet", "mobile"]),
  rendering: z.enum(["settled", "partial", "incomplete"]),
  pages: z.number().int(), findings: z.number().int(), requests: z.number().int(),
}));
export type ScanHistory = z.infer<typeof scanHistorySchema>;

export function listScanHistory(options: CallOptions = {}) {
  return request(scanHistorySchema, { path: "/api/v1/registry/history", method: "GET", timeoutMs: STATUS_TIMEOUT_MS }, options);
}

export function registerDynamicSite(data: z.infer<typeof dynamicRegisterSchema>, options: CallOptions = {}) {
  return request(dynamicWebsiteSchema, { path: "/api/v1/registry/register", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data }, options);
}

export function startDynamicVerification(data: z.infer<typeof dynamicVerifyStartSchema>, options: CallOptions = {}) {
  return request(dynamicChallengeSchema, { path: "/api/v1/registry/verify/start", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data }, options);
}

export function completeDynamicVerification(data: z.infer<typeof siteKeySchema>, options: CallOptions = {}) {
  return request(dynamicVerifyCompleteSchema, { path: "/api/v1/registry/verify/complete", method: "POST", timeoutMs: LIVE_TIMEOUT_MS, body: data }, options);
}

export function revokeDynamicSite(data: z.infer<typeof siteKeySchema>, options: CallOptions = {}) {
  return request(dynamicWebsiteSchema, { path: "/api/v1/registry/revoke", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data }, options);
}

export const dynamicInspectionRequestSchema = inspectionRequestSchema.extend({
  permission_confirmed: z.boolean().default(false),
  dependency_origins: z.array(z.string().min(1).max(266)).max(5).optional(),
  dependencies_confirmed: z.boolean().optional(),
  render_wait_ms: z.number().int().min(1000).max(30000).optional(),
  max_pages: z.number().int().min(1).max(8).optional(),
  max_depth: z.number().int().min(0).max(3).optional(),
  request_limit: z.number().int().min(40).max(120).optional(),
  response_byte_limit: z.number().int().min(8 * 1024 * 1024).max(24 * 1024 * 1024).optional(),
  staging_confirmed: z.boolean().optional(),
  browser_mode: browserModeSchema.optional(),
  browser_session_confirmed: z.boolean().optional(),
  continuation_pages: z.number().int().min(0).max(4).optional(),
  resume_token: z.string().regex(/^[a-f0-9]{32}$/).optional(),
  device: z.enum(["desktop", "tablet", "mobile"]).optional(),
  check_accessibility: z.boolean().optional(),
});

export type DynamicInspectionInput = z.infer<typeof dynamicInspectionRequestSchema>;

export function inspectDynamicSite(data: DynamicInspectionInput, options: CallOptions = {}) {
  return guarded("live-scan", options, true, () =>
    request(inspectionSchema, { path: "/api/v1/registry/inspect", method: "POST", timeoutMs: dynamicInspectionTimeout(data), body: data }, options));
}


export const inspectionControlSchema = siteKeySchema.extend({ paused: z.boolean() });

export function controlInspection(data: z.infer<typeof inspectionControlSchema>, options: CallOptions = {}) {
  return request(z.object({ paused: z.boolean() }), {
    path: "/api/v1/registry/inspect/control", method: "POST", timeoutMs: STATUS_TIMEOUT_MS, body: data,
  }, options);
}
