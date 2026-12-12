/**
 * Tests for the session history (`src/lib/scan-history.ts`).
 *
 * Phase 6 adds no database, so this module *is* the persistence layer. The
 * tests pin down the three properties the dashboard and the honesty rules rely
 * on: a run is recorded once, the store stays bounded, and sample data can
 * never be mistaken for a scan this session actually performed.
 */

import { beforeEach, describe, expect, it } from "vitest";

import { SAMPLE_HISTORY, SAMPLE_RUN } from "@/lib/demo-data";
import type { Severity } from "@/lib/mirror-contracts";
import {
  HISTORY_KEY,
  LAST_RUN_KEY,
  MAX_HISTORY,
  clearHistory,
  getRun,
  historyEntries,
  lastRunId,
  newRunId,
  runBugs,
  saveRun,
  sessionRuns,
  sessionSummary,
  toHistoryEntry,
} from "@/lib/scan-history";
import { makeBug, makeCrawl, makeRun, makeSuite } from "./mirror-fixtures";

const EMPTY_SEVERITY: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };

beforeEach(() => {
  clearHistory();
});

describe("saveRun", () => {
  it("records a run's real counts, not estimates", () => {
    const run = makeRun();
    saveRun(run);

    const entries = historyEntries();
    expect(entries).toHaveLength(1);
    expect(entries[0]).toMatchObject({
      id: run.id,
      kind: "demo",
      targetUrl: run.targetUrl,
      pages: 2,
      findings: 1,
      confirmed: 1,
      suspected: 0,
      urgent: 0,
      durationMs: run.durationMs,
    });
    expect(entries[0]!.bySeverity).toEqual({ ...EMPTY_SEVERITY, medium: 1 });
    expect(getRun(run.id)).toBe(run);
    expect(lastRunId()).toBe(run.id);
  });

  it("stores metadata only — never a screenshot or page body", () => {
    saveRun(makeRun({ screenshot: "iVBORw0KGgo=", suite: makeSuite() }));
    const raw = window.sessionStorage.getItem(HISTORY_KEY) ?? "";
    expect(raw).not.toContain("iVBOR");
    expect(raw).not.toContain("playwright_source");
    expect(Object.keys(historyEntries()[0]!).sort()).toEqual(
      ["bySeverity", "confirmed", "durationMs", "findings", "id", "kind", "label", "pages", "startedAt", "suspected", "targetUrl", "urgent"].sort(),
    );
  });

  it("replaces a run stored under the same id instead of counting it twice", () => {
    const run = makeRun();
    saveRun(run);
    saveRun({ ...run, replay: null, crawl: makeCrawl({ bugs: [] }) });

    const entries = historyEntries();
    expect(entries).toHaveLength(1);
    expect(entries[0]!.findings).toBe(0);
    expect(sessionRuns()).toHaveLength(1);
  });

  it("keeps the store bounded and returns rows newest first", () => {
    for (let index = 0; index < MAX_HISTORY + 5; index += 1) {
      saveRun(makeRun({ id: `run-${index}` }));
    }
    const entries = historyEntries();
    expect(entries).toHaveLength(MAX_HISTORY);
    expect(entries[0]!.id).toBe(`run-${MAX_HISTORY + 4}`);
  });

  it("counts a finding from a persona run too, and only once", () => {
    const shared = makeBug({ fingerprint: "shared" });
    const run = makeRun({
      crawl: makeCrawl({ bugs: [shared] }),
      simulation: {
        persona: "mobile",
        seed: 7,
        max_actions: 20,
        latency_ms: 900,
        pages: [],
        actions: [],
        findings: [],
        bugs: [shared, makeBug({ fingerprint: "persona-only", severity: "critical" })],
        limits_reached: [],
        requests_used: 1,
        response_bytes: 10,
      },
    });

    expect(runBugs(run).map((bug) => bug.fingerprint)).toEqual(["shared", "persona-only"]);
    const entry = toHistoryEntry(run);
    expect(entry.findings).toBe(2);
    expect(entry.urgent).toBe(1);
  });
});

describe("boundary tolerance", () => {
  it("backfills per-severity counts on a row an older build wrote", () => {
    window.sessionStorage.setItem(
      HISTORY_KEY,
      JSON.stringify([{ id: "legacy", kind: "live", findings: 3, confirmed: 1, suspected: 2 }]),
    );
    const entries = historyEntries();
    expect(entries).toHaveLength(1);
    expect(entries[0]!.bySeverity).toEqual(EMPTY_SEVERITY);
    expect(entries[0]!.findings).toBe(3);
  });

  it("degrades to an empty history rather than throwing on unusable storage", () => {
    window.sessionStorage.setItem(HISTORY_KEY, "definitely not json");
    expect(historyEntries()).toEqual([]);

    window.sessionStorage.setItem(HISTORY_KEY, JSON.stringify({ not: "an array" }));
    expect(historyEntries()).toEqual([]);
  });
});

describe("sessionSummary", () => {
  it("returns null when the session has run nothing", () => {
    expect(sessionSummary()).toBeNull();
    expect(sessionSummary([])).toBeNull();
  });

  it("adds up only the rows it was given", () => {
    const summary = sessionSummary(SAMPLE_HISTORY);
    expect(summary).not.toBeNull();
    expect(summary).toMatchObject({
      scans: 2,
      findings: 6,
      confirmed: 5,
      suspected: 1,
      urgent: 2,
      pages: 8,
      durationMs: 212_000,
      averageDurationMs: 106_000,
    });
    expect(summary!.bySeverity).toEqual({ critical: 0, high: 2, medium: 3, low: 1, info: 0 });
  });
});

describe("clearHistory", () => {
  it("removes both the rows and the last-run pointer", () => {
    saveRun(makeRun());
    clearHistory();
    expect(historyEntries()).toEqual([]);
    expect(lastRunId()).toBeNull();
    expect(getRun("run-1")).toBeUndefined();
    expect(window.sessionStorage.getItem(LAST_RUN_KEY)).toBeNull();
  });
});

describe("run ids", () => {
  it("mints locally unique, prefix-labelled ids", () => {
    const ids = new Set([newRunId("demo"), newRunId("demo"), newRunId("live")]);
    expect(ids.size).toBe(3);
    expect(newRunId("demo").startsWith("demo-")).toBe(true);
  });
});

describe("demo and live stay separate", () => {
  it("never writes sample rows into the session history", () => {
    saveRun(makeRun());
    const ids = historyEntries().map((entry) => entry.id);
    expect(ids).not.toContain("sample-1");
    expect(ids).not.toContain("sample-2");
  });

  it("labels every sample row as sample data", () => {
    expect(SAMPLE_HISTORY.length).toBeGreaterThan(0);
    expect(SAMPLE_HISTORY.every((entry) => entry.id.startsWith("sample-"))).toBe(true);
  });

  it("cannot offer a replay for the sample run, because no request produced it", () => {
    expect(SAMPLE_RUN.demoRequest).toBeNull();
    expect(SAMPLE_RUN.replay).toBeNull();
  });
});

it("retains only the origin of live targets in session metadata", () => {
  saveRun(makeRun({ kind: "live", targetUrl: "https://approved.test/private?token=secret#details" }));
  expect(historyEntries()[0]?.targetUrl).toBe("https://approved.test");
  expect(sessionStorage.getItem(HISTORY_KEY)).not.toMatch(/private|secret|details/);
});
