/**
 * Scan results (Phase 6, objective 5).
 *
 * Two modes share one renderer:
 *
 *  * **A stored run** — `/results?run=<id>` looks the run up in the session
 *    store and renders whatever the backend actually returned. If the run is
 *    gone (a hard reload clears the in-memory store) the page says so instead of
 *    quietly falling back to sample data.
 *  * **Demo mode** — `/results` with no `run` renders `SAMPLE_RUN`, which is
 *    shaped exactly like a stored run, so the same components draw both. Demo
 *    mode is labelled on every panel it touches.
 *
 * Nothing on this page is derived from a value the backend did not send: no
 * percentage, no estimated page count, and no "passed" badge without a real
 * replay result.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { z } from "zod";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bug,
  CircleHelp,
  Clock3,
  Code2,
  FileCode2,
  FlaskConical,
  GitBranch,
  Globe2,
  Layers,
  Loader2,
  Network,
  RotateCcw,
  ScanLine,
  Search,
  ShieldAlert,
  TerminalSquare,
  UserRound,
} from "lucide-react";
import { toast } from "sonner";

import { AppShell, PageHeading, SectionLabel } from "@/components/mirror-ui";
import { NavGraph } from "@/components/nav-graph";
import { FindingDetail } from "@/components/finding-detail";
import { RegressionPanel, ReplaySummary } from "@/components/regression-panel";
import {
  CopyButton,
  DemoDataBadge,
  DownloadButton,
  EmptyState,
  ErrorNotice,
  LiveBadge,
  SectionCard,
  SeverityBadge,
} from "@/components/mirror-bits";
import { SAMPLE_RUN } from "@/lib/demo-data";
import { getRun, runBugs, saveRun, type ScanRun } from "@/lib/scan-history";
import {
  SEVERITY_ORDER,
  categoryLabel,
  collectFailedRequests,
  collectJavascriptErrors,
  confidenceLabel,
  countFindings,
  formatDuration,
  hostLabel,
  pngDataUrl,
  severityDot,
  severityLabel,
  severityRank,
} from "@/lib/mirror-format";
import { replayDemoSuite } from "@/lib/mirror-api";
import type { ApiError } from "@/lib/mirror-backend";
import type { BugFinding, Confidence, PageObservation, Severity } from "@/lib/mirror-contracts";

const searchSchema = z.object({ run: z.string().optional() });

export const Route = createFileRoute("/results")({
  validateSearch: searchSchema,
  component: ResultsPage,
  head: () => ({
    meta: [
      { title: "Scan results — MIRROR" },
      {
        name: "description",
        content:
          "Inspect a MIRROR run: the real navigation graph, every detected issue with its evidence, and the regression tests generated from them.",
      },
      { property: "og:title", content: "Scan results — MIRROR" },
      {
        property: "og:description",
        content:
          "Inspect a MIRROR run: the real navigation graph, every detected issue with its evidence, and the regression tests generated from them.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

export function ResultsPage() {
  const search = Route.useSearch();
  const stored = search.run ? getRun(search.run) : undefined;

  if (search.run && !stored) return <MissingRun runId={search.run} />;
  return <RunReport run={stored ?? SAMPLE_RUN} sample={stored === undefined} />;
}

/** A stored run is gone — almost always because the page was hard-reloaded. */
function MissingRun({ runId }: { runId: string }) {
  return (
    <AppShell active="results">
      <PageHeading eyebrow="RUN NOT AVAILABLE" title="Scan results" />
      <EmptyState
        icon={<CircleHelp className="size-5" />}
        title="This run is no longer in memory"
        description="MIRROR keeps a completed run in memory for the current session only, and it deliberately stores no screenshots or page content on disk. A hard reload, or opening this link in a new tab, clears it. Start a new scan — or explore the labelled demo report below."
        action={
          <div className="flex flex-wrap items-center justify-center gap-2">
            <Link
              to="/scan/new"
              search={{ url: undefined }}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-3.5 text-xs font-semibold text-primary-foreground transition hover:brightness-110"
            >
              <ScanLine className="size-3.5" /> New scan
            </Link>
            <Link to="/results" className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3.5 text-xs text-muted-foreground transition hover:text-foreground">
              Open the demo report <ArrowRight className="size-3.5" />
            </Link>
          </div>
        }
      />
      <p className="mt-4 text-center font-mono text-[10px] text-muted-foreground">requested run · {runId}</p>
    </AppShell>
  );
}

type SortKey = "severity" | "category" | "title" | "url";
type VerificationFilter = "all" | "confirmed" | "suspected";
type SeverityFilter = "all" | Severity;

/** Deterministic UTC stamp, so server and client render the same string. */
function stamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`;
}

function RunReport({ run, sample }: { run: ScanRun; sample: boolean }) {
  const startCapture = pngDataUrl(run.screenshot);
  const bugs = useMemo(() => runBugs(run), [run]);
  const counts = useMemo(() => countFindings(bugs), [bugs]);
  const pages = useMemo<PageObservation[]>(() => {
    const fromSimulation = (run.simulation?.pages ?? []).map((visit) => visit.observation);
    const known = new Set(run.crawl.pages.map((page) => page.url));
    return [...run.crawl.pages, ...fromSimulation.filter((page) => !known.has(page.url))];
  }, [run]);
  const javascriptErrors = useMemo(() => collectJavascriptErrors(pages), [pages]);
  const failedRequests = useMemo(() => collectFailedRequests(pages), [pages]);
  const countsByUrl = useMemo(() => {
    const map: Record<string, number> = {};
    for (const bug of bugs) map[bug.url] = (map[bug.url] ?? 0) + 1;
    return map;
  }, [bugs]);

  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const [verification, setVerification] = useState<VerificationFilter>("all");
  const [sort, setSort] = useState<SortKey>("severity");
  const [selectedFingerprint, setSelectedFingerprint] = useState<string | null>(bugs[0]?.fingerprint ?? null);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = bugs.filter((bug) => {
      if (severity !== "all" && bug.severity !== severity) return false;
      if (verification !== "all" && bug.verification !== verification) return false;
      if (!needle) return true;
      return (
        bug.title.toLowerCase().includes(needle) ||
        bug.description.toLowerCase().includes(needle) ||
        bug.url.toLowerCase().includes(needle) ||
        categoryLabel(bug.category).toLowerCase().includes(needle)
      );
    });
    const sorted = [...filtered];
    sorted.sort((a, b) => {
      if (sort === "severity") return severityRank(a.severity) - severityRank(b.severity) || a.title.localeCompare(b.title);
      if (sort === "category") return categoryLabel(a.category).localeCompare(categoryLabel(b.category)) || a.title.localeCompare(b.title);
      if (sort === "url") return a.url.localeCompare(b.url) || a.title.localeCompare(b.title);
      return a.title.localeCompare(b.title);
    });
    return sorted;
  }, [bugs, query, severity, sort, verification]);

  const selected = visible.find((bug) => bug.fingerprint === selectedFingerprint) ?? visible[0] ?? null;
  const selectedPage = selected ? pages.find((page) => page.url === selected.url) : undefined;
  const pageByUrl = useMemo(() => new Map(pages.map((page) => [page.url, page])), [pages]);

  const limitsReached = run.crawl.limits_reached;
  const unreachable = run.crawl.graph.nodes.filter((node) => node.state === "failed" || node.state === "blocked");
  const unsupportedTests = (run.suite?.tests ?? []).filter((test) => test.generation_status === "unsupported");
  const isLive = run.kind === "live";

  return (
    <AppShell active="results">
      <PageHeading
        eyebrow={sample ? "DEMO REPORT · SAMPLE DATA" : `${isLive ? "LIVE" : "DEMONSTRATION"} RUN · ${stamp(run.startedAt)}`}
        title="Scan results"
        description={
          sample
            ? "A labelled preview of the report MIRROR produces, shaped exactly like a stored run. No scan produced these numbers."
            : run.label
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            {sample ? <DemoDataBadge /> : <LiveBadge label={isLive ? "Live scan" : "Reviewed fixture"} />}
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card/60 px-3 py-2 text-[10px] text-muted-foreground">
              <Clock3 className="size-3" /> {formatDuration(run.durationMs)}
            </span>
          </div>
        }
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card/50 px-3.5 py-3 sm:px-4">
        <div className="flex min-w-0 items-center gap-2">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
            <Globe2 className="size-3.5" />
          </span>
          <span className="truncate text-sm font-medium" title={run.targetUrl}>
            {hostLabel(run.targetUrl)}
          </span>
          <span className="hidden truncate font-mono text-[10px] text-muted-foreground sm:inline">{run.targetUrl}</span>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[10px] text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-primary" /> {run.crawl.graph.nodes.length} pages mapped
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-primary/60" /> {run.crawl.graph.edges.length} navigation edges
          </span>
          <span className="font-mono">
            {run.crawl.requests_used} requests · {Math.round(run.crawl.response_bytes / 1024)} KiB
          </span>
        </div>
      </div>

      {!sample && (
        <p className="mb-5 flex items-start gap-2 rounded-lg border border-border bg-card/40 px-3.5 py-2.5 text-[10px] leading-5 text-muted-foreground">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-warning" />
          Run detail lives in memory for this session only, and no screenshot or page content is written to disk. Reloading the page clears it; the dashboard keeps only a metadata row.
        </p>
      )}

      {run.kind === "demo" && run.simulation && (
        <p className="mb-4 rounded-lg border border-primary/25 bg-primary/5 p-3 text-xs leading-5">
          The {run.simulation.persona} journey used the separate trail library. Issue totals include its findings.
          The graph, start capture and tests describe the selected case.
        </p>
      )}
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Run summary">
        <SummaryCard label="Pages explored" value={String(run.crawl.pages.length)} note={`${run.crawl.graph.nodes.length} in the graph`} icon={<GitBranch className="size-4" />} />
        <SummaryCard label="Issues detected" value={String(counts.total)} note={sample ? "sample" : "from this run"} tone="warning" icon={<ShieldAlert className="size-4" />} />
        <SummaryCard label="Confirmed" value={String(counts.confirmed)} note="proven from evidence" tone="critical" icon={<Bug className="size-4" />} />
        <SummaryCard label="Suspected" value={String(counts.suspected)} note="low confidence" icon={<CircleHelp className="size-4" />} />
      </section>

      {(limitsReached.length > 0 || unreachable.length > 0) && (
        <div className="mt-5 flex flex-wrap items-start gap-3 rounded-lg border border-warning/25 bg-warning/5 px-3.5 py-3 text-[10px] leading-5 text-muted-foreground">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />
          <div className="min-w-0">
            <p className="font-medium text-foreground">This scan did not cover everything</p>
            {limitsReached.length > 0 && (
              <p className="mt-1">
                The crawler stopped on {limitsReached.map((limit) => limit.replace(/_/g, " ")).join(", ")}. Everything below is what it did reach — nothing beyond the limit was guessed.
              </p>
            )}
            {unreachable.length > 0 && (
              <p className="mt-1">
                {unreachable.length} {unreachable.length === 1 ? "page" : "pages"} could not be loaded:{" "}
                <span className="font-mono">{unreachable.map((node) => node.url).join(", ")}</span>
              </p>
            )}
          </div>
        </div>
      )}

      <section className="mt-6 grid items-start gap-4 2xl:grid-cols-[1.1fr_0.9fr]">
        <SectionCard className="p-4 sm:p-5">
          <SectionLabel
            trailing={
              <span className="flex items-center gap-1.5 font-mono text-[9px] text-muted-foreground">
                <Activity className="size-3" /> SELECT A NODE
              </span>
            }
          >
            Navigation graph
          </SectionLabel>
          <NavGraph
            graph={run.crawl.graph}
            countsByUrl={countsByUrl}
            selectedUrl={selected?.url ?? null}
            onSelect={(url) => {
              const first = bugs.find((bug) => bug.url === url);
              if (first) setSelectedFingerprint(first.fingerprint);
            }}
          />
          <p className="mt-2.5 text-[9px] text-muted-foreground">
            Nodes show discovered pages and edges show links. Select a page to inspect its first finding.
          </p>
          {startCapture && (
            <details className="mt-4 border-t border-border pt-3">
              <summary className="cursor-pointer text-xs font-medium text-primary">Inspect start page screenshot</summary>
              <img src={startCapture} loading="lazy" alt="Start page captured during the crawl" className="mt-3 max-h-96 w-full rounded-lg object-contain" />
              <p className="mt-1 break-all font-mono text-[10px] text-muted-foreground">{run.crawl.start_url}</p>
            </details>
          )}
        </SectionCard>

        <SectionCard className="p-4 sm:p-5">
          <SectionLabel
            trailing={
              <span className="font-mono text-[9px] text-muted-foreground">
                {counts.total} {counts.total === 1 ? "ISSUE" : "ISSUES"}
              </span>
            }
          >
            Severity and confidence
          </SectionLabel>

          {counts.total === 0 ? (
            <p className="text-[11px] leading-5 text-muted-foreground">
              The detection engine reported no issues for this run. That is a real result, not missing data.
            </p>
          ) : (
            <>
              <SeverityBar bySeverity={counts.bySeverity} total={counts.total} />

              <div className="mt-5 space-y-2">
                {SEVERITY_ORDER.filter((entry) => counts.bySeverity[entry] > 0).map((entry) => (
                  <div key={entry} className="flex items-center gap-2.5 text-xs">
                    <span className={`size-2 rounded-full ${severityDot(entry)}`} />
                    <span className="flex-1 text-muted-foreground">{severityLabel(entry)}</span>
                    <span className="font-mono">{counts.bySeverity[entry]}</span>
                  </div>
                ))}
              </div>

              <div className="mt-5 border-t border-border pt-4">
                <p className="mb-3 text-[10px] uppercase tracking-[0.12em] text-muted-foreground">Confidence classification</p>
                <ConfidenceRows bugs={bugs} />
                <p className="mt-3 text-[10px] leading-5 text-muted-foreground">
                  The engine only claims a bug it can prove from evidence, so a low-confidence finding is always labelled <span className="font-medium text-foreground">Suspected</span> rather than Confirmed.
                </p>
              </div>

              {counts.categories.length > 0 && (
                <div className="mt-5 border-t border-border pt-4">
                  <p className="mb-3 text-[10px] uppercase tracking-[0.12em] text-muted-foreground">Detector categories</p>
                  <div className="flex flex-wrap gap-1.5">
                    {counts.categories.map((entry) => (
                      <span key={entry.category} className="inline-flex items-center gap-1.5 rounded border border-border bg-background/60 px-2 py-1 text-[10px]">
                        {categoryLabel(entry.category)}
                        <span className="font-mono text-muted-foreground">{entry.count}</span>
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {(counts.personas.length > 0 || run.simulation) && (
                <div className="mt-5 border-t border-border pt-4">
                  <p className="mb-3 flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
                    <UserRound className="size-3" /> Affected personas
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {counts.personas.map((persona) => (
                      <span key={persona} className="rounded border border-border bg-background/60 px-2 py-1 font-mono text-[10px]">
                        {persona}
                      </span>
                    ))}
                  </div>
                  {run.simulation && (
                    <p className="mt-3 text-[10px] leading-5 text-muted-foreground">
                      Persona run: <span className="font-mono text-foreground/80">{run.simulation.persona}</span> · seed{" "}
                      <span className="font-mono text-foreground/80">{run.simulation.seed}</span> ·{" "}
                      {run.simulation.actions.length} recorded {run.simulation.actions.length === 1 ? "action" : "actions"} ·{" "}
                      {formatDuration(run.simulation.latency_ms)}
                    </p>
                  )}
                </div>
              )}
            </>
          )}
        </SectionCard>
      </section>

      <section className="mt-6 grid items-start gap-4 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <SectionCard className="overflow-hidden">
          <div className="border-b border-border p-4 sm:p-5">
            <SectionLabel trailing={<span className="font-mono text-[9px] text-muted-foreground">{visible.length} SHOWN</span>}>Issues</SectionLabel>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="relative sm:col-span-2">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
                <input
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Search a title, page or detector"
                  aria-label="Search issues"
                  className="h-10 w-full rounded-lg border border-input bg-background pl-9 pr-3 text-xs outline-hidden focus:border-primary/60 focus:ring-2 focus:ring-primary/10"
                />
              </div>
              <label className="block">
                <span className="mb-1.5 block text-[10px] text-muted-foreground">Severity</span>
                <select
                  value={severity}
                  onChange={(event) => setSeverity(event.target.value as SeverityFilter)}
                  className="h-9 w-full appearance-none rounded-lg border border-input bg-background px-2.5 text-xs outline-hidden focus:border-primary/60"
                >
                  <option value="all">All severities</option>
                  {SEVERITY_ORDER.map((entry) => (
                    <option key={entry} value={entry}>
                      {severityLabel(entry)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1.5 block text-[10px] text-muted-foreground">Verification</span>
                <select
                  value={verification}
                  onChange={(event) => setVerification(event.target.value as VerificationFilter)}
                  className="h-9 w-full appearance-none rounded-lg border border-input bg-background px-2.5 text-xs outline-hidden focus:border-primary/60"
                >
                  <option value="all">Confirmed and suspected</option>
                  <option value="confirmed">Confirmed only</option>
                  <option value="suspected">Suspected only</option>
                </select>
              </label>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] text-muted-foreground">Sort</span>
              {(["severity", "category", "title", "url"] as SortKey[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={sort === key}
                  onClick={() => setSort(key)}
                  className={`rounded-md border px-2.5 py-1 text-[10px] capitalize transition ${sort === key ? "border-primary/45 bg-primary/10 text-foreground" : "border-border bg-background/60 text-muted-foreground hover:text-foreground"}`}
                >
                  {key === "url" ? "page" : key}
                </button>
              ))}
              {(query || severity !== "all" || verification !== "all") && (
                <button
                  type="button"
                  onClick={() => {
                    setQuery("");
                    setSeverity("all");
                    setVerification("all");
                  }}
                  className="ml-auto inline-flex items-center gap-1 text-[10px] text-muted-foreground transition hover:text-foreground"
                >
                  <RotateCcw className="size-3" /> Reset
                </button>
              )}
            </div>
          </div>

          {visible.length === 0 ? (
            <p className="px-4 py-8 text-center text-[11px] leading-5 text-muted-foreground sm:px-5">
              {counts.total === 0
                ? "The detection engine found nothing to report for this run."
                : "No issue matches the current filters. Widen or reset them to see the rest of the run."}
            </p>
          ) : (
            <ul className="max-h-[560px] divide-y divide-border/70 overflow-y-auto" aria-label="Detected issues">
              {visible.map((bug) => {
                const active = selected?.fingerprint === bug.fingerprint;
                return (
                  <li key={bug.fingerprint}>
                    <button
                      type="button"
                      aria-pressed={active}
                      onClick={() => setSelectedFingerprint(bug.fingerprint)}
                      className={`grid w-full grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-3 px-4 py-3 text-left transition hover:bg-secondary/25 sm:px-5 ${active ? "bg-primary/[0.045]" : ""}`}
                    >
                      <SeverityBadge severity={bug.severity} />
                      <span className="min-w-0">
                        <span className="block text-[11px] font-medium leading-4">{bug.title}</span>
                        <span className="mt-1 block truncate font-mono text-[9px] text-muted-foreground">{bug.url}</span>
                        <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[9px] text-muted-foreground">{categoryLabel(bug.category)}</span>
                          <span className={`font-mono text-[9px] ${bug.verification === "confirmed" ? "text-success" : "text-warning"}`}>
                            {bug.verification}
                          </span>
                          <span className="font-mono text-[9px] text-muted-foreground">{bug.device}</span>
                        </span>
                      </span>
                      <ArrowRight className="mt-1 size-3.5 text-muted-foreground" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </SectionCard>

        <SectionCard className="p-4 sm:p-5">
          <SectionLabel
            trailing={
              <span className="font-mono text-[9px] text-muted-foreground">
                {selected ? categoryLabel(selected.category).toUpperCase() : "NO SELECTION"}
              </span>
            }
          >
            Issue detail
          </SectionLabel>
          {selected ? (
            <FindingDetail
              bug={selected}
              page={selectedPage}
              screenshot={screenshotFor(run, selected)}
              screenshotCaption={
                run.simulation?.pages.some((visit) => visit.observation.url === selected.url)
                  ? "Captured by the persona simulation during this run."
                  : "Captured by the scanner during this run."
              }
            />
          ) : (
            <p className="py-8 text-center text-[11px] text-muted-foreground">Select an issue to inspect its evidence.</p>
          )}
        </SectionCard>
      </section>

      <section className="mt-6 grid items-start gap-4 xl:grid-cols-2">
        <SectionCard className="p-4 sm:p-5">
          <SectionLabel
            trailing={<span className="font-mono text-[9px] text-muted-foreground">{javascriptErrors.length} OBSERVED</span>}
          >
            <span className="flex items-center gap-2">
              <TerminalSquare className="size-4 text-critical" /> JavaScript errors
            </span>
          </SectionLabel>
          {javascriptErrors.length === 0 ? (
            <p className="text-[11px] leading-5 text-muted-foreground">No uncaught JavaScript error was reported while this run was loading pages.</p>
          ) : (
            <ul className="space-y-2">
              {javascriptErrors.map((entry) => (
                <li
                  key={entry.message}
                  className="rounded-lg border border-border bg-background px-3 py-2.5"
                >
                  <p className="break-words font-mono text-[9px] leading-5 text-critical">{entry.message}</p>
                  <p className="mt-1 break-all font-mono text-[8px] text-muted-foreground">{entry.url}</p>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard className="p-4 sm:p-5">
          <SectionLabel trailing={<span className="font-mono text-[9px] text-muted-foreground">{failedRequests.length} OBSERVED</span>}>
            <span className="flex items-center gap-2">
              <Network className="size-4 text-warning" /> Network failures
            </span>
          </SectionLabel>
          {failedRequests.length === 0 ? (
            <p className="text-[11px] leading-5 text-muted-foreground">Every request this run observed completed.</p>
          ) : (
            <ul className="space-y-2">
              {failedRequests.map((request) => (
                <li key={`${request.method}-${request.url}`} className="rounded-lg border border-border bg-background/60 px-3 py-2.5">
                  <p className="break-all font-mono text-[9px] leading-5">
                    <span className="text-critical">{request.status_code ?? request.error ?? "failed"}</span> {request.method} {request.url}
                  </p>
                  <p className="mt-1 break-all font-mono text-[8px] text-muted-foreground">on {request.page}</p>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </section>

      <section className="mt-6">
        <SectionCard className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-4 sm:px-5">
            <div className="min-w-0">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <FlaskConical className="size-4 text-primary" /> Regression tests
              </h2>
              <p className="mt-1.5 text-[10px] text-muted-foreground">
                {run.suite
                  ? `${run.suite.generated} generated · ${run.suite.unsupported} unsupported · built in ${formatDuration(run.suite.duration_ms)}`
                  : "No suite was generated for this run."}
              </p>
            </div>
            {run.suite && (
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                <CopyButton text={run.suite.playwright_source} label="Copy full spec" />
                <DownloadButton filename="mirror-suite.json" content={JSON.stringify(run.suite, null, 2)} mime="application/json" label="Suite JSON" />
              </div>
            )}
          </div>

          <div className="p-4 sm:p-5">
            {run.suite ? (
              <RegressionWorkspace key={run.id} run={run} bugs={bugs} />
            ) : (
              <EmptyState
                icon={<FlaskConical className="size-5" />}
                title="No regression suite for this run"
                description="This run was configured as crawl-only, or the generator had nothing it could assert on. MIRROR never invents selectors or steps to fill the gap."
                action={
                  <Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3.5 text-xs text-muted-foreground transition hover:text-foreground">
                    Configure a run with tests <ArrowRight className="size-3.5" />
                  </Link>
                }
              />
            )}
          </div>
        </SectionCard>
      </section>

      {unsupportedTests.length > 0 && (
        <div className="mt-4 rounded-lg border border-warning/25 bg-warning/5 px-3.5 py-3 text-[10px] leading-5 text-muted-foreground">
          <p className="flex items-center gap-1.5 font-medium text-warning">
            <AlertTriangle className="size-3.5" /> {unsupportedTests.length} finding{unsupportedTests.length === 1 ? "" : "s"} could not be turned into a test
          </p>
          <p className="mt-1.5">
            Every unsupported entry names the condition that blocked generation. The detector still reported the finding — it is the assertion, not the bug, that MIRROR refuses to guess.
          </p>
        </div>
      )}

      {run.simulation && run.simulation.actions.length > 0 && (
        <section className="mt-6">
          <SectionCard className="p-4 sm:p-5">
            <SectionLabel trailing={<span className="font-mono text-[9px] text-muted-foreground">{run.simulation.actions.length} ACTIONS</span>}>
              <span className="flex items-center gap-2">
                <UserRound className="size-4 text-primary" /> Persona journey · {run.simulation.persona}
              </span>
            </SectionLabel>
            <ol className="space-y-2">
              {run.simulation.actions.map((action) => (
                <li key={action.step} className="rounded-lg border border-border bg-background/60 px-3.5 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[9px] text-primary">#{String(action.step).padStart(2, "0")}</span>
                    <span className="rounded border border-border bg-secondary px-1.5 py-0.5 font-mono text-[9px]">{action.kind}</span>
                    <span className="min-w-0 truncate text-[11px]">{action.target || action.url}</span>
                  </div>
                  {action.value !== null && action.value !== "" && <p className="mt-1.5 break-words font-mono text-[9px] text-muted-foreground">value · {action.value}</p>}
                  {action.checks.length > 0 && (
                    <ul className="mt-2 space-y-1">
                      {action.checks.map((check) => (
                        <li key={`${action.step}-${check.name}`} className="flex flex-wrap items-baseline gap-1.5 text-[10px]">
                          <span className={check.passed ? "text-success" : "text-critical"}>{check.passed ? "✓" : "✕"}</span>
                          <span className="font-medium">{check.name}</span>
                          <span className="text-muted-foreground">expected {check.expected} · actual {check.actual}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ol>
            <p className="mt-3 text-[10px] leading-5 text-muted-foreground">
              {run.simulation.limits_reached.length > 0
                ? `The persona run stopped on ${run.simulation.limits_reached.map((entry) => entry.replace(/_/g, " ")).join(", ")}.`
                : "The persona completed its journey within the backend's action budget."}
            </p>
          </SectionCard>
        </section>
      )}

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3.5 text-xs text-muted-foreground transition hover:text-foreground">
          <ScanLine className="size-3.5" /> Run another scan
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/dashboard" className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3.5 text-xs text-muted-foreground transition hover:text-foreground">
            <Layers className="size-3.5" /> Session overview
          </Link>
          {sample && (
            <span className="inline-flex items-center gap-2 rounded-lg border border-primary/25 bg-primary/5 px-3.5 py-2 font-mono text-[10px] text-primary">
              <FileCode2 className="size-3.5" /> sample report
            </span>
          )}
        </div>
      </div>
    </AppShell>
  );
}

/** The generated suite, plus the replay control when a replay is possible. */
function RegressionWorkspace({ run, bugs }: { run: ScanRun; bugs: readonly BugFinding[] }) {
  const [replay, setReplay] = useState(run.replay);
  const [state, setState] = useState<"idle" | "running">("idle");
  const [error, setError] = useState<ApiError | null>(null);

  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  async function startReplay() {
    if (!run.demoRequest || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setState("running");
    setError(null);
    try {
      const outcome = await replayDemoSuite({ data: run.demoRequest, signal: controller.signal });
      if (controller.signal.aborted) return;
      if (outcome.ok) {
        setReplay(outcome.data);
        saveRun({ ...run, replay: outcome.data });
        toast.success("Replay finished", {
          description: `${outcome.data.generated} tests ran against both reviewed fixture trees.`,
        });
      } else {
        setError(outcome.error);
      }
    } catch {
      if (!controller.signal.aborted) {
        setError({ kind: "error", status: 0, message: "Replay interrupted. Check the scanner and retry." });
      }
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setState("idle");
    }
  }

  return (
    <div className="space-y-4">
      {run.demoRequest && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background/60 px-3.5 py-3">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-[11px] font-medium">
              <Code2 className="size-3.5 text-primary" /> Controlled replay
            </p>
            <p className="mt-1 text-[10px] leading-5 text-muted-foreground">
              Regenerates the reviewed suite across all cases and runs each supported test on both trees. The comparison covers more than this report.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void startReplay()}
            disabled={state === "running"}
            className="inline-flex h-9 shrink-0 items-center gap-2 rounded-lg bg-primary px-3.5 text-xs font-semibold text-primary-foreground transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {state === "running" ? <Loader2 className="size-3.5 animate-spin" /> : <FlaskConical className="size-3.5" />}
            {state === "running" ? "Replaying…" : replay ? "Replay again" : "Run the replay"}
          </button>
        </div>
      )}

      {error && <ErrorNotice error={error} className="mb-1" />}
      {replay && <ReplaySummary replay={replay} />}

      {run.suite && <RegressionPanel suite={run.suite} replay={replay} bugs={bugs} replaying={state === "running"} />}
    </div>
  );
}

function SeverityBar({ bySeverity, total }: { bySeverity: Record<Severity, number>; total: number }) {
  if (total === 0) return null;
  return (
    <div className="flex h-2.5 overflow-hidden rounded-full border border-border bg-background" role="img" aria-label="Severity breakdown">
      {SEVERITY_ORDER.filter((entry) => bySeverity[entry] > 0).map((entry) => (
        <span key={entry} className={severityDot(entry)} style={{ width: `${(bySeverity[entry] / total) * 100}%` }} title={`${severityLabel(entry)}: ${bySeverity[entry]}`} />
      ))}
    </div>
  );
}

function ConfidenceRows({ bugs }: { bugs: readonly BugFinding[] }) {
  const order: Confidence[] = ["high", "medium", "low"];
  const counts = order.map((level) => ({ level, count: bugs.filter((bug) => bug.confidence === level).length }));
  return (
    <div className="space-y-2">
      {counts.map((entry) => (
        <div key={entry.level} className="flex items-center gap-2.5 text-xs">
          <span className={`size-2 rounded-full ${entry.level === "high" ? "bg-success" : entry.level === "medium" ? "bg-warning" : "bg-critical"}`} />
          <span className="flex-1 text-muted-foreground">{confidenceLabel(entry.level)}</span>
          <span className="font-mono">{entry.count}</span>
        </div>
      ))}
    </div>
  );
}

/**
 * The only screenshot that genuinely belongs to a finding: one captured by the
 * persona run on the same URL, or the single-page capture when the finding is
 * on the crawl's start page. Otherwise there is no image, and the detail panel
 * says so.
 */
function screenshotFor(run: ScanRun, bug: BugFinding): string | null {
  const fromSimulation = run.simulation?.pages.find((visit) => visit.observation.url === bug.url)?.screenshot_base64;
  if (fromSimulation) return fromSimulation;
  return bug.url === run.crawl.start_url ? run.screenshot : null;
}

function SummaryCard({
  label,
  value,
  note,
  icon,
  tone = "primary",
}: {
  label: string;
  value: string;
  note: string;
  icon: React.ReactNode;
  tone?: "primary" | "warning" | "critical" | "success";
}) {
  const toneClass =
    tone === "warning" ? "bg-warning/10 text-warning" : tone === "critical" ? "bg-critical/10 text-critical" : tone === "success" ? "bg-success/10 text-success" : "bg-primary/10 text-primary";
  return (
    <div className="rounded-xl border border-border bg-card/60 p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[10px] text-muted-foreground sm:text-xs">{label}</p>
        <span className={`flex size-7 items-center justify-center rounded-md ${toneClass}`}>{icon}</span>
      </div>
      <div className="mt-3 flex items-baseline gap-2">
        <span className="font-mono text-2xl font-medium">{value}</span>
        <span className="text-[9px] text-muted-foreground">{note}</span>
      </div>
    </div>
  );
}
