/**
 * Overview (Phase 6, objective 8).
 *
 * Two data sources, never mixed:
 *
 *  * **This session** — the metadata rows `scan-history.ts` keeps for runs that
 *    really happened, in this browser session, through the scan workbench.
 *  * **Sample data** — `SAMPLE_HISTORY`, plainly labelled, so the interface can
 *    still be explored without starting a scan.
 *
 * The history is read in an effect rather than during render because it lives in
 * `sessionStorage`: reading it on the server would render one thing and hydrate
 * into another. An unknown state therefore renders as "no runs yet", never as
 * invented numbers.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import {
  CircleCheck,
  Clock3,
  ExternalLink,
  FlaskConical,
  Layers3,
  ScanLine,
  ShieldAlert,
  Trash2,
} from "lucide-react";

import { AppShell, MetricCard, PageHeading, SectionLabel } from "@/components/mirror-ui";
import { DemoDataBadge, EmptyState } from "@/components/mirror-bits";
import { SAMPLE_HISTORY } from "@/lib/demo-data";
import { clearHistory, historyEntries, sessionSummary, type ScanHistoryEntry } from "@/lib/scan-history";
import { SEVERITY_ORDER, formatDuration, hostLabel, severityDot, severityLabel } from "@/lib/mirror-format";
import type { Severity } from "@/lib/mirror-contracts";

export const Route = createFileRoute("/dashboard")({
  component: DashboardPage,
  head: () => ({
    meta: [
      { title: "Overview — MIRROR" },
      {
        name: "description",
        content: "Review the scans this session has run, their findings and severity breakdown. Sample data is available separately for exploring the interface.",
      },
      { property: "og:title", content: "Overview — MIRROR" },
      {
        property: "og:description",
        content: "Review the scans this session has run, their findings and severity breakdown.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

type Source = "session" | "sample";

function DashboardPage() {
  // `null` means "not read yet". It keeps the first render identical on the
  // server and in the browser, before `sessionStorage` has been touched.
  const [rows, setRows] = useState<readonly ScanHistoryEntry[] | null>(null);
  const [source, setSource] = useState<Source>("session");

  const reload = useCallback(() => setRows(historyEntries()), []);

  useEffect(() => {
    reload();
  }, [reload]);

  const sessionRows = rows ?? [];
  const hasSession = sessionRows.length > 0;
  const sample = source === "sample";
  const view = sample ? SAMPLE_HISTORY : sessionRows;
  const summary = useMemo(() => sessionSummary(view), [view]);

  function reset() {
    clearHistory();
    reload();
  }

  return (
    <AppShell active="dashboard">
      <PageHeading
        eyebrow="SESSION OVERVIEW"
        title="Overview"
        description="A quick read on the paths you’ve explored and the rough edges you’ve found."
        action={
          <Link
            to="/scan/new"
            search={{ url: undefined }}
            className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110"
          >
            <ScanLine className="size-4" /> New scan
          </Link>
        }
      />

      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card/50 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Dashboard data source" className="flex rounded-lg border border-border bg-background/60 p-0.5">
            <SourceTab selected={!sample} onClick={() => setSource("session")} label="This session" />
            <SourceTab selected={sample} onClick={() => setSource("sample")} label="Sample data" />
          </div>
          {sample ? (
            <DemoDataBadge />
          ) : (
            <span className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.1em] text-success">
              <span className="status-dot bg-success" /> Real runs
            </span>
          )}
        </div>
        {sample ? (
          <p className="text-[10px] leading-4 text-muted-foreground">Illustrative numbers for exploring the interface. No scan produced them.</p>
        ) : (
          hasSession && (
            <button
              type="button"
              onClick={reset}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-[10px] text-muted-foreground transition hover:text-foreground"
            >
              <Trash2 className="size-3" /> Clear session history
            </button>
          )
        )}
      </div>

      {view.length === 0 ? (
        <EmptyState
          icon={<ScanLine className="size-4" />}
          title="No scans in this session yet"
          description="Overview counts only the runs this browser session has actually performed. Nothing is stored on a server, and nothing is invented to fill the space."
          action={
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Link
                to="/scan/new"
                search={{ url: undefined }}
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110"
              >
                <FlaskConical className="size-4" /> Run a demonstration scan
              </Link>
              <button
                type="button"
                onClick={() => setSource("sample")}
                className="inline-flex h-10 items-center rounded-lg border border-border bg-background px-4 text-sm font-medium transition hover:border-primary/40 hover:bg-primary/5"
              >
                Explore with sample data
              </button>
            </div>
          }
        />
      ) : (
        <>
          <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label={sample ? "Sample scan metrics" : "Session scan metrics"}>
            <MetricCard label="Total scans" value={String(summary?.scans ?? 0)} note={sample ? "sample" : "this session"} icon={<ScanLine className="size-4" />} />
            <MetricCard
              label="Findings discovered"
              value={String(summary?.findings ?? 0)}
              note={`across ${summary?.scans ?? 0} ${summary?.scans === 1 ? "scan" : "scans"}`}
              tone="warning"
              icon={<ShieldAlert className="size-4" />}
            />
            <MetricCard
              label="Confirmed"
              value={String(summary?.confirmed ?? 0)}
              note={`${summary?.suspected ?? 0} suspected`}
              tone="success"
              icon={<CircleCheck className="size-4" />}
            />
            <MetricCard
              label="Avg. run duration"
              value={summary ? formatDuration(summary.averageDurationMs) : "—"}
              note={sample ? "sample" : "wall clock"}
              tone="critical"
              icon={<Clock3 className="size-4" />}
            />
          </section>

          <section className="mt-7 grid gap-4 xl:grid-cols-[1.55fr_0.85fr]">
            <RunActivity entries={view} sample={sample} />
            <SeverityBreakdown bySeverity={summary?.bySeverity ?? EMPTY_SEVERITY} />
          </section>

          <section className="mt-8">
            <SectionLabel
              trailing={
                sample ? (
                  <span className="font-mono text-[10px] text-muted-foreground">SAMPLE DATA</span>
                ) : (
                  <span className="font-mono text-[10px] text-muted-foreground">{view.length} OF {view.length} SHOWN</span>
                )
              }
            >
              Recent runs
            </SectionLabel>
            <RunsTable entries={view} sample={sample} />
            <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
              {sample
                ? "All dashboard activity above is illustrative sample content. Switch to “This session” to see buttons backed by real runs."
                : "Rows show the runs this browser session performed. A run’s detail lives in memory, so a hard reload keeps the row but not the report. No screenshots or page content are stored."}
            </p>
          </section>

          <section className="mt-8 grid gap-3 md:grid-cols-3">
            <MiniInsight icon={<Layers3 className="size-4" />} label="Pages explored" value={`${summary?.pages ?? 0} ${summary?.pages === 1 ? "page" : "pages"}`} />
            <MiniInsight icon={<ShieldAlert className="size-4" />} label="Urgent findings (critical + high)" value={String(summary?.urgent ?? 0)} />
            <MiniInsight
              icon={<Clock3 className="size-4" />}
              label="Longest run"
              value={view.length > 0 ? formatDuration(Math.max(...view.map((entry) => entry.durationMs))) : "—"}
            />
          </section>
        </>
      )}
    </AppShell>
  );
}

const EMPTY_SEVERITY: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };

function SourceTab({ selected, onClick, label }: { selected: boolean; onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`rounded-[6px] px-3 py-1.5 text-[11px] font-medium transition ${selected ? "bg-primary/12 text-foreground" : "text-muted-foreground hover:text-foreground"}`}
    >
      {label}
    </button>
  );
}

/** Per-run findings, stacked by severity. Every bar is one real run. */
function RunActivity({ entries, sample }: { entries: readonly ScanHistoryEntry[]; sample: boolean }) {
  const bars = useMemo(() => entries.slice(0, 8).slice().reverse(), [entries]);
  const peak = Math.max(0, ...bars.map((entry) => entry.findings));

  return (
    <article className="rounded-xl border border-border bg-card/65 p-4 sm:p-5">
      <SectionLabel
        trailing={<span className="font-mono text-[10px] text-muted-foreground">{sample ? "SAMPLE DATA" : `LAST ${bars.length} ${bars.length === 1 ? "RUN" : "RUNS"}`}</span>}
      >
        Scan activity
      </SectionLabel>
      <div className="flex h-[200px] items-end justify-between gap-3 border-b border-l border-border/80 px-3 pb-0 pt-3 sm:h-[220px] sm:px-6">
        {bars.map((entry) => (
          <div key={entry.id} className="flex h-full flex-1 flex-col items-center justify-end gap-2">
            <div
              className="flex w-full max-w-10 flex-col justify-end overflow-hidden rounded-t-md border border-border/50 bg-background"
              style={{ height: peak > 0 ? `${Math.max(4, Math.round((entry.findings / peak) * 100))}%` : "0%" }}
              title={`${entry.label} — ${entry.findings} ${entry.findings === 1 ? "finding" : "findings"}`}
            >
              {SEVERITY_ORDER.slice()
                .reverse()
                .map((severity) =>
                  entry.bySeverity[severity] > 0 ? (
                    <div
                      key={severity}
                      className={severityDot(severity)}
                      style={{ height: `${(entry.bySeverity[severity] / Math.max(1, entry.findings)) * 100}%` }}
                      aria-hidden="true"
                    />
                  ) : null,
                )}
            </div>
            <span className="mb-2 font-mono text-[9px] text-muted-foreground">{weekdayLabel(entry.startedAt)}</span>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[10px] text-muted-foreground">
        {SEVERITY_ORDER.filter((severity) => severity !== "info").map((severity) => (
          <span key={severity} className="flex items-center gap-1.5">
            <i className={`size-2 rounded-sm ${severityDot(severity)}`} /> {severityLabel(severity)}
          </span>
        ))}
        <span className="ml-auto">Bars are scaled to {peak} {peak === 1 ? "finding" : "findings"}</span>
      </div>
    </article>
  );
}

function SeverityBreakdown({ bySeverity }: { bySeverity: Record<Severity, number> }) {
  const total = SEVERITY_ORDER.reduce((sum, severity) => sum + bySeverity[severity], 0);

  return (
    <article className="rounded-xl border border-border bg-card/65 p-4 sm:p-5">
      <SectionLabel>Finding severity</SectionLabel>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="font-mono text-[34px] font-medium tracking-tight">{total}</span>
        <span className="text-[10px] text-muted-foreground">{total === 1 ? "finding" : "findings"} in these runs</span>
      </div>
      <div className="mt-5 flex h-2.5 overflow-hidden rounded-full border border-border/60 bg-background" role="img" aria-label={`Severity breakdown: ${SEVERITY_ORDER.map((severity) => `${severityLabel(severity)} ${bySeverity[severity]}`).join(", ")}`}>
        {SEVERITY_ORDER.filter((severity) => bySeverity[severity] > 0).map((severity) => (
          <div key={severity} className={severityDot(severity)} style={{ width: `${(bySeverity[severity] / Math.max(1, total)) * 100}%` }} />
        ))}
      </div>
      <div className="mt-6 space-y-3.5">
        {SEVERITY_ORDER.map((severity) => (
          <div key={severity} className="flex min-w-[110px] items-center gap-2 text-xs">
            <span className={`size-2 rounded-full ${severityDot(severity)}`} />
            <span className="flex-1 text-muted-foreground">{severityLabel(severity)}</span>
            <span className="font-mono font-medium">{bySeverity[severity]}</span>
          </div>
        ))}
      </div>
      <div className="mt-6 border-t border-border pt-4 text-[10px] leading-4 text-muted-foreground">
        Severity is assigned by the detection engine’s deterministic rules; low-confidence findings are labelled suspected rather than dropped.
      </div>
    </article>
  );
}

function RunsTable({ entries, sample }: { entries: readonly ScanHistoryEntry[]; sample: boolean }) {
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card/55">
      <div className="hidden grid-cols-[minmax(0,1.6fr)_1fr_0.8fr_0.8fr_0.7fr_auto] gap-3 border-b border-border bg-secondary/25 px-5 py-3 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground md:grid">
        <span>Target</span>
        <span>Last run</span>
        <span>Findings</span>
        <span>Confirmed</span>
        <span>Pages</span>
        <span />
      </div>
      {entries.map((entry, index) => (
        <Link
          key={entry.id}
          to="/results"
          search={sample ? { run: undefined } : { run: entry.id }}
          className={`grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 px-4 py-4 transition hover:bg-secondary/25 sm:px-5 md:grid-cols-[minmax(0,1.6fr)_1fr_0.8fr_0.8fr_0.7fr_auto] ${index < entries.length - 1 ? "border-b border-border/70" : ""}`}
        >
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className={`status-dot ${entry.findings > 0 ? "bg-warning" : "bg-success"}`} />
              <span className="truncate text-sm font-medium">{hostLabel(entry.targetUrl)}</span>
            </div>
            <span className="ml-[18px] mt-1 block truncate text-[10px] text-muted-foreground">{entry.label}</span>
            <span className="ml-[18px] mt-1 block text-[10px] text-muted-foreground md:hidden">
              {stamp(entry.startedAt)} · {formatDuration(entry.durationMs)} · {entry.pages} {entry.pages === 1 ? "page" : "pages"}
            </span>
          </div>
          <span className="hidden text-xs text-muted-foreground md:block">
            {stamp(entry.startedAt)}
            <span className="mt-1 block font-mono text-[9px]">{formatDuration(entry.durationMs)}</span>
          </span>
          <span className="flex items-center gap-1.5 text-xs">
            <span className={entry.findings > 0 ? "text-warning" : "text-success"}>{entry.findings}</span>
            {entry.urgent > 0 && <span className="font-mono text-[9px] text-critical">{entry.urgent} urgent</span>}
          </span>
          <span className="hidden text-xs text-muted-foreground md:block">
            {entry.confirmed} <span className="text-[10px]">/ {entry.suspected} suspected</span>
          </span>
          <span className="hidden font-mono text-xs text-muted-foreground md:block">{entry.pages}</span>
          <span className="hidden size-7 items-center justify-center rounded-md text-muted-foreground md:flex">
            <ExternalLink className="size-3.5" />
          </span>
        </Link>
      ))}
    </div>
  );
}

function MiniInsight({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="flex items-center gap-3 rounded-lg border border-border bg-card/45 px-4 py-3">
      <span className="flex size-8 items-center justify-center rounded-md bg-secondary text-muted-foreground">{icon}</span>
      <div>
        <p className="text-[10px] text-muted-foreground">{label}</p>
        <p className="mt-1 text-xs font-medium">{value}</p>
      </div>
    </div>
  );
}

/**
 * Weekday initial for a run's start time, computed in UTC so a server render and
 * the browser agree. Falls back to a dot for a timestamp we cannot parse.
 */
function weekdayLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "·";
  return ["S", "M", "T", "W", "T", "F", "S"][date.getUTCDay()] ?? "·";
}

/** A deterministic UTC stamp, so both renders produce the same string. */
function stamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "unknown time";
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getUTCDate())} ${MONTHS[date.getUTCMonth()]} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
