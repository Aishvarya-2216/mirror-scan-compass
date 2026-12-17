/**
 * The regression-testing interface (Phase 6, objective 7).
 *
 * The single rule this component enforces: **a test is only described as
 * executed when the backend reported an execution.** `ReplayExecutor` is the
 * only thing that ever touches a browser, and its results arrive as
 * `ReplayResult` rows inside a `DemoReplayResult`. Without those rows the panel
 * says "not run" — it never infers a pass from the presence of generated code.
 */

import { useState } from "react";
import { CheckCircle2, CircleSlash, Code2, FlaskConical, HelpCircle, Info, TriangleAlert, XCircle } from "lucide-react";

import { CodeBlock, CopyButton, DownloadButton, EmptyState, KeyValueRow, SeverityBadge } from "./mirror-bits";
import { categoryLabel, formatDuration } from "@/lib/mirror-format";
import type { BugFinding, DemoReplayResult, GeneratedTest, RegressionSuite, ReplayResult } from "@/lib/mirror-contracts";

export interface RegressionPanelProps {
  suite: RegressionSuite;
  /** Real replay outcomes, when the backend was asked to replay the suite. */
  replay?: DemoReplayResult | null;
  /** The findings the suite was generated from, for the "associated bug" block. */
  bugs?: readonly BugFinding[];
  /** Set while a replay is in flight. */
  replaying?: boolean;
}

function outcomeTone(outcome: ReplayResult["outcome"]): { className: string; icon: typeof CheckCircle2; label: string } {
  switch (outcome) {
    case "passed":
      return { className: "border-success/25 bg-success/10 text-success", icon: CheckCircle2, label: "Passed" };
    case "failed":
      return { className: "border-critical/25 bg-critical/10 text-critical", icon: XCircle, label: "Failed" };
    case "unsupported":
      return { className: "border-border bg-secondary text-muted-foreground", icon: CircleSlash, label: "Unsupported" };
    default:
      return { className: "border-warning/25 bg-warning/10 text-warning", icon: HelpCircle, label: "Inconclusive" };
  }
}

function ReplayOutcomeCard({ title, result, note }: { title: string; result: ReplayResult; note: string }) {
  const tone = outcomeTone(result.outcome);
  const Icon = tone.icon;
  return (
    <div className="rounded-lg border border-border bg-background/60 p-3.5">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[11px] font-medium">{title}</p>
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-mono text-[9px] ${tone.className}`}>
          <Icon className="size-3" /> {tone.label}
        </span>
      </div>
      <p className="mt-2 text-[10px] text-muted-foreground">{note}</p>
      <div className="mt-2.5">
        <KeyValueRow label="Duration" value={formatDuration(result.duration_ms)} mono />
        <KeyValueRow label="Assertions" value={`${result.assertions_passed} / ${result.assertions_run} passed`} mono />
        {result.failed_assertion && <KeyValueRow label="Failed assertion" value={result.failed_assertion} mono />}
      </div>
      {result.message && <p className="mt-2 text-[10px] leading-5 text-muted-foreground">{result.message}</p>}
      {result.evidence.length > 0 && (
        <ul className="mt-2 space-y-1">
          {result.evidence.slice(0, 6).map((line, index) => (
            <li key={`${index}-${line}`} className="break-words font-mono text-[9px] leading-5 text-muted-foreground">
              {line}
            </li>
          ))}
        </ul>
      )}
      {result.console_errors.length > 0 && (
        <div className="mt-2">
          <p className="text-[9px] uppercase tracking-[0.1em] text-muted-foreground">Console errors</p>
          {result.console_errors.map((message) => (
            <p key={message} className="mt-1 break-words font-mono text-[9px] leading-5 text-critical">{message}</p>
          ))}
        </div>
      )}
      {result.failed_requests.length > 0 && (
        <div className="mt-2">
          <p className="text-[9px] uppercase tracking-[0.1em] text-muted-foreground">Failed requests</p>
          {result.failed_requests.map((request) => (
            <p key={request} className="mt-1 break-words font-mono text-[9px] leading-5 text-warning">{request}</p>
          ))}
        </div>
      )}
    </div>
  );
}

export function RegressionPanel({ suite, replay = null, bugs = [], replaying = false }: RegressionPanelProps) {
  const [selectedId, setSelectedId] = useState<string | null>(suite.tests[0]?.test_id ?? null);

  if (suite.tests.length === 0) {
    return (
      <EmptyState
        icon={<FlaskConical className="size-5" />}
        title="No regression tests for this run"
        description="The generator produced no tests because the scan reported no findings it can assert on. MIRROR does not invent selectors or steps to fill the gap."
      />
    );
  }

  const selected = suite.tests.find((test) => test.test_id === selectedId) ?? suite.tests[0]!;
  const entry = replay?.entries.find((item) => item.test.test_id === selected.test_id) ?? null;
  const supported = selected.generation_status === "generated";
  const exportJson = JSON.stringify(selected, null, 2);
  const source = selected.playwright_source || "";
  const { width, height } = selected.viewport;

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,280px)_minmax(0,1fr)]">
      <div className="min-w-0">
        <div className="rounded-lg border border-border bg-background/50 p-3">
          <p className="text-[10px] uppercase tracking-[0.12em] text-muted-foreground">Generated tests</p>
          <p className="mt-1 font-mono text-lg">{suite.generated}</p>
          <p className="mt-1 text-[10px] text-muted-foreground">
            {suite.unsupported} could not be turned into a test · generated in {formatDuration(suite.duration_ms)}
          </p>
        </div>
        <ul className="mt-3 max-h-[430px] space-y-1.5 overflow-y-auto pr-1" aria-label="Generated regression tests">
          {suite.tests.map((test) => (
            <li key={test.test_id}>
              <button
                type="button"
                onClick={() => setSelectedId(test.test_id)}
                aria-pressed={test.test_id === selected.test_id}
                className={`w-full rounded-lg border px-3 py-2.5 text-left transition ${test.test_id === selected.test_id ? "border-primary/45 bg-primary/5" : "border-border bg-card/60 hover:border-primary/30"}`}
              >
                <span className="flex items-center gap-1.5">
                  <SeverityBadge severity={test.severity} />
                  {test.generation_status === "unsupported" && <span className="font-mono text-[8px] uppercase text-muted-foreground">unsupported</span>}
                </span>
                <span className="mt-2 block text-[11px] font-medium leading-4">{test.title}</span>
                <span className="mt-1 block font-mono text-[9px] text-muted-foreground">{categoryLabel(test.category)}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div className="min-w-0 space-y-4">
        <div className="rounded-xl border border-border bg-card/60 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-primary">Generated test</p>
              <h3 className="mt-1.5 text-sm font-semibold">{selected.title}</h3>
              <p className="mt-1.5 text-[11px] leading-5 text-muted-foreground">{selected.description}</p>
            </div>
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <CopyButton text={source} label="Copy code" />
              <DownloadButton filename={`${selected.test_id}.spec.ts`} content={source} mime="text/typescript" label="Download .spec.ts" />
              <DownloadButton filename={`${selected.test_id}.json`} content={exportJson} mime="application/json" label="JSON" />
            </div>
          </div>

          <div className="mt-3">
            <KeyValueRow label="Test id" value={selected.test_id} mono />
            <KeyValueRow label="Target" value={selected.target_url} mono />
            <KeyValueRow label="Category" value={categoryLabel(selected.category)} />
            <KeyValueRow label="Device" value={`${selected.device}${width && height ? ` · ${width} × ${height}` : ""}`} mono />
            <KeyValueRow label="Found by" value={selected.persona} />
            <KeyValueRow label="Generation" value={supported ? "Generated" : "Unsupported"} />
          </div>

          {!supported && (
            <div className="mt-3 rounded-lg border border-warning/25 bg-warning/5 p-3">
              <p className="flex items-center gap-1.5 text-[10px] font-medium text-warning"><TriangleAlert className="size-3" /> Why this finding is not covered</p>
              <ul className="mt-2 space-y-1">
                {selected.unsupported_conditions.length > 0 ? (
                  selected.unsupported_conditions.map((condition) => (
                    <li key={condition} className="text-[11px] leading-5 text-muted-foreground">• {condition}</li>
                  ))
                ) : (
                  <li className="text-[11px] leading-5 text-muted-foreground">The generator marked this finding unsupported without recording a reason.</li>
                )}
              </ul>
            </div>
          )}
        </div>

        {bugs.length > 0 && (
          <div className="rounded-xl border border-border bg-card/60 p-4">
            <p className="text-[11px] font-semibold">Findings this suite was built from</p>
            <ul className="mt-2 space-y-1.5">
              {bugs.map((bug) => (
                <li key={bug.fingerprint} className="flex flex-wrap items-center gap-2 text-[11px]">
                  <SeverityBadge severity={bug.severity} />
                  <span className="min-w-0 truncate">{bug.title}</span>
                  <span className="font-mono text-[9px] text-muted-foreground">{categoryLabel(bug.category)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {source ? (
          <CodeBlock filename={`${selected.test_id}.spec.ts`} code={source} meta="TypeScript · @playwright/test" />
        ) : (
          <p className="flex items-center gap-2 rounded-lg border border-dashed border-border px-3 py-2.5 text-[10px] text-muted-foreground">
            <Info className="size-3.5" /> No Playwright source was exported for this test.
          </p>
        )}

        <div className="rounded-xl border border-border bg-card/60 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold"><Code2 className="size-3.5 text-primary" /> Controlled replay</p>
            {replaying && <span className="font-mono text-[9px] text-primary">replaying…</span>}
          </div>

          {entry ? (
            <>
              <p className="mt-2 text-[10px] leading-5 text-muted-foreground">
                Both runs below are real executions reported by the backend's replay engine, served from the same reviewed origin.
              </p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <ReplayOutcomeCard title="Buggy fixture" result={entry.buggy} note="The test is expected to reproduce the defect here." />
                <ReplayOutcomeCard title="Corrected fixture" result={entry.corrected} note="The same test is expected to pass once the defect is fixed." />
              </div>
            </>
          ) : selected.generation_status === "unsupported" ? (
            <p className="mt-2 flex items-start gap-2 text-[10px] leading-5 text-muted-foreground">
              <CircleSlash className="mt-0.5 size-3.5 shrink-0" />
              This finding has no executable test, so the replay engine never ran it. Nothing was executed.
            </p>
          ) : (
            <p className="mt-2 flex items-start gap-2 text-[10px] leading-5 text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              Not run in this session. Generated code on its own is not evidence that a test passes — ask the backend to replay the suite to get real results.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

/** Aggregate replay summary, used above the panel. */
export function ReplaySummary({ replay }: { replay: DemoReplayResult }) {
  const reproduced = replay.entries.filter((entry) => entry.buggy.outcome === "failed").length;
  const corrected = replay.entries.filter((entry) => entry.corrected.outcome === "passed").length;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-lg border border-border bg-background/60 px-3.5 py-2.5 text-[10px] text-muted-foreground">
      <span className="flex items-center gap-1.5"><FlaskConical className="size-3.5 text-primary" /> {replay.entries.length} tests replayed</span>
      <span className="flex items-center gap-1.5"><XCircle className="size-3.5 text-critical" /> {reproduced} reproduced the bug</span>
      <span className="flex items-center gap-1.5"><CheckCircle2 className="size-3.5 text-success" /> {corrected} passed on the corrected fixture</span>
      <span className="font-mono">{formatDuration(replay.duration_ms)}</span>
    </div>
  );
}
