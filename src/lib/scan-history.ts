/**
 * Session-scoped run history — the only "database" Phase 6 adds.
 *
 * Design decision (documented in `docs/phase6-integration.md`):
 *
 *  * **The full run lives in memory only.** Crawl results, screenshots and
 *    generated tests are held in a module-level `Map` for the life of the
 *    server/browser session. Nothing is written to disk and nothing is sent
 *    anywhere.
 *  * **Only metadata survives a navigation.** A summary row (counts and
 *    duration — never a screenshot, never page HTML, never console text) is
 *    written to `sessionStorage`, which the browser discards when the tab
 *    closes. This is what lets the dashboard show an honest recent-runs list
 *    without persisting sensitive website content.
 *  * **The store is capped.** At most 20 summary rows and 12 in-memory runs,
 *    so a long session cannot grow without bound.
 *
 * Because the store is deliberately ephemeral, a hard reload loses the run
 * detail. The results page says so plainly instead of pretending to still have
 * the data.
 */

import type { BugFinding, CrawlResult, DemoReplayResult, DemoFixtureName, RegressionSuite, Severity, SimulationResult } from "./mirror-contracts";
import { countFindings } from "./mirror-format";

export type RunKind = "demo" | "live";

/**
 * The exact reviewed request a demonstration run was started with. Kept so the
 * results page can ask the backend to replay the generated suite later without
 * inventing a fixture, a path or a page bound.
 */
export interface DemoRunBody {
  fixture: DemoFixtureName;
  path: string;
  max_depth?: number;
  max_pages?: number;
  include_screenshot: boolean;
}

/** Everything one scan produced, kept in memory for this session only. */
export interface ScanRun {
  id: string;
  kind: RunKind;
  /** Short human label, e.g. "Demonstration · broken-link". */
  label: string;
  targetUrl: string;
  startedAt: string;
  durationMs: number;
  crawl: CrawlResult;
  /** A genuine capture from this run, or null when none was taken. */
  screenshot: string | null;
  suite: RegressionSuite | null;
  replay: DemoReplayResult | null;
  /** Demos use the separate reviewed trail library. Live runs use the crawl URL. */
  simulation: SimulationResult | null;
  /** Present for demonstration runs: which reviewed tree was scanned. */
  fixture: string | null;
  /** Present for demonstration runs: the request a replay would repeat. */
  demoRequest: DemoRunBody | null;
}

/**
 * Every finding this run genuinely produced, from the crawl and from the
 * persona run when there was one. De-duplicated by fingerprint so the same
 * defect seen twice is still one finding.
 */
export function runBugs(run: ScanRun): BugFinding[] {
  const seen = new Map<string, BugFinding>();
  for (const bug of [...run.crawl.bugs, ...(run.simulation?.bugs ?? [])]) {
    if (!seen.has(bug.fingerprint)) seen.set(bug.fingerprint, bug);
  }
  return Array.from(seen.values());
}

/** The metadata-only row written to `sessionStorage`. */
export interface ScanHistoryEntry {
  id: string;
  kind: RunKind;
  label: string;
  targetUrl: string;
  startedAt: string;
  durationMs: number;
  pages: number;
  findings: number;
  confirmed: number;
  suspected: number;
  /** Findings at `critical` or `high` severity. */
  urgent: number;
  /** Real per-severity counts, so the dashboard needs no second data source. */
  bySeverity: Record<Severity, number>;
}

export const HISTORY_KEY = "mirror.history.v1";
export const LAST_RUN_KEY = "mirror.last-run.v1";
export const MAX_HISTORY = 20;
export const MAX_RUNS = 12;

const runs = new Map<string, ScanRun>();

function storage(): Storage | null {
  try {
    if (typeof window === "undefined" || !window.sessionStorage) return null;
    return window.sessionStorage;
  } catch {
    // Private mode or a blocked storage partition: degrade to memory only.
    return null;
  }
}

function historyTarget(value: string): string {
  try {
    return new URL(value).origin;
  } catch {
    return "";
  }
}

function readHistory(): ScanHistoryEntry[] {
  const store = storage();
  if (!store) return [];
  try {
    const raw = store.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((entry): entry is ScanHistoryEntry => typeof entry === "object" && entry !== null && "id" in entry)
      // A row written by an older build has no per-severity counts. Backfill it
      // rather than dropping the row: the browser store is a boundary we do not
      // control, and a missing field must not break the dashboard.
      .map((entry) => ({
        ...entry,
        targetUrl: entry.kind === "live" ? historyTarget(entry.targetUrl) : entry.targetUrl,
        bySeverity: entry.bySeverity ?? { critical: 0, high: 0, medium: 0, low: 0, info: 0 },
      }));
  } catch {
    return [];
  }
}

function writeHistory(entries: ScanHistoryEntry[]): void {
  const store = storage();
  if (!store) return;
  try {
    store.setItem(HISTORY_KEY, JSON.stringify(entries.slice(0, MAX_HISTORY)));
  } catch {
    // Quota or a blocked store: the in-memory run is still usable.
  }
}

/** Build the metadata row for a run. Counts come from the run itself. */
export function toHistoryEntry(run: ScanRun): ScanHistoryEntry {
  const counts = countFindings(runBugs(run));
  return {
    id: run.id,
    kind: run.kind,
    label: run.label,
    targetUrl: run.kind === "live" ? historyTarget(run.targetUrl) : run.targetUrl,
    startedAt: run.startedAt,
    durationMs: run.durationMs,
    pages: run.crawl.pages.length,
    findings: counts.total,
    confirmed: counts.confirmed,
    suspected: counts.suspected,
    urgent: counts.bySeverity.critical + counts.bySeverity.high,
    bySeverity: counts.bySeverity,
  };
}

let counter = 0;

/** A locally unique, sortable id. Never sent to the backend. */
export function newRunId(prefix: RunKind): string {
  counter += 1;
  return `${prefix}-${Date.now().toString(36)}-${counter.toString(36)}`;
}

/**
 * Store a run, or update one already stored under the same id.
 *
 * Calling it twice with the same id (for example after a replay adds results to
 * a run) replaces the row rather than duplicating it, so the dashboard never
 * counts one run twice.
 */
export function saveRun(run: ScanRun): ScanRun {
  runs.set(run.id, run);
  while (runs.size > MAX_RUNS) {
    const oldest = runs.keys().next();
    if (oldest.done) break;
    runs.delete(oldest.value);
  }
  writeHistory([toHistoryEntry(run), ...readHistory().filter((entry) => entry.id !== run.id)].slice(0, MAX_HISTORY));
  const store = storage();
  try {
    store?.setItem(LAST_RUN_KEY, run.id);
  } catch {
    // Ignored: the id is a convenience, not a requirement.
  }
  return run;
}

export function getRun(id: string | undefined | null): ScanRun | undefined {
  if (!id) return undefined;
  return runs.get(id);
}

export function lastRunId(): string | null {
  try {
    return storage()?.getItem(LAST_RUN_KEY) ?? null;
  } catch {
    return null;
  }
}

/** Metadata rows, newest first. Empty when storage is unavailable. */
export function historyEntries(): ScanHistoryEntry[] {
  return readHistory();
}

/** In-memory runs, newest first. */
export function sessionRuns(): ScanRun[] {
  return Array.from(runs.values()).reverse();
}

export function clearHistory(): void {
  runs.clear();
  const store = storage();
  try {
    store?.removeItem(HISTORY_KEY);
    store?.removeItem(LAST_RUN_KEY);
  } catch {
    // Nothing to do: clearing is best-effort by definition.
  }
}

/** Aggregated statistics over the session — or `null` when there is nothing. */
export function sessionSummary(entries: readonly ScanHistoryEntry[] = historyEntries()) {
  if (entries.length === 0) return null;
  const totals = entries.reduce(
    (accumulator, entry) => ({
      findings: accumulator.findings + entry.findings,
      confirmed: accumulator.confirmed + entry.confirmed,
      suspected: accumulator.suspected + entry.suspected,
      urgent: accumulator.urgent + entry.urgent,
      pages: accumulator.pages + entry.pages,
      durationMs: accumulator.durationMs + entry.durationMs,
      bySeverity: {
        critical: accumulator.bySeverity.critical + entry.bySeverity.critical,
        high: accumulator.bySeverity.high + entry.bySeverity.high,
        medium: accumulator.bySeverity.medium + entry.bySeverity.medium,
        low: accumulator.bySeverity.low + entry.bySeverity.low,
        info: accumulator.bySeverity.info + entry.bySeverity.info,
      },
    }),
    {
      findings: 0,
      confirmed: 0,
      suspected: 0,
      urgent: 0,
      pages: 0,
      durationMs: 0,
      bySeverity: { critical: 0, high: 0, medium: 0, low: 0, info: 0 } as Record<Severity, number>,
    },
  );
  return {
    scans: entries.length,
    ...totals,
    averageDurationMs: Math.round(totals.durationMs / entries.length),
  };
}
