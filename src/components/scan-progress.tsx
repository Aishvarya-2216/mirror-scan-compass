/**
 * Scan progress.
 *
 * The backend exposes no job id and reports no per-page progress: a crawl is a
 * single HTTP request that answers when it is finished. Rather than fake a
 * percentage or a "12 of 20 pages" counter, this component shows the four steps
 * of the request the UI genuinely performs, a real elapsed timer, the limits
 * the scan will honour, and a cancel control that stops waiting.
 *
 * Cancelling stops MIRROR waiting. It does not kill a Chromium run that is
 * already in flight — the backend enforces its own 15 s live-scan deadline,
 * 180 s demonstration deadline and single-slot lock, and says so here.
 */

import { useEffect, useState } from "react";
import { CircleDot, Loader2, ShieldCheck, X } from "lucide-react";

import { formatDuration } from "@/lib/mirror-format";

export type ScanPhase = "preparing" | "requesting" | "scanning" | "validating";

const PHASES: { id: ScanPhase; label: string; detail: string }[] = [
  { id: "preparing", label: "Validating configuration", detail: "Checking the URL, permission flag and limits against the backend's bounds." },
  { id: "requesting", label: "Contacting the local scanner", detail: "Sending one request to the FastAPI backend on loopback." },
  { id: "scanning", label: "Browser session in progress", detail: "Chromium is loading the page and collecting evidence." },
  { id: "validating", label: "Validating the response", detail: "Checking every field against MIRROR's typed contracts." },
];

export interface ScanProgressProps {
  phase: ScanPhase;
  startedAt: number;
  /** What is being scanned, e.g. the target host or the fixture name. */
  subject: string;
  /** Real, already-decided limits (pages, depth, device). */
  facts: { label: string; value: string }[];
  onCancel?: () => void;
}

export function ScanProgress({ phase, startedAt, subject, facts, onCancel }: ScanProgressProps) {
  const [elapsed, setElapsed] = useState(() => Date.now() - startedAt);

  useEffect(() => {
    const timer = setInterval(() => setElapsed(Date.now() - startedAt), 250);
    return () => clearInterval(timer);
  }, [startedAt]);

  const activeIndex = PHASES.findIndex((entry) => entry.id === phase);

  return (
    <section aria-live="polite" className="rounded-xl border border-border bg-card/60 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-primary">Scan in progress</p>
          <h2 className="mt-2 truncate text-lg font-semibold tracking-tight">{subject}</h2>
          <p className="mt-1.5 text-xs text-muted-foreground">
            Elapsed <span className="font-mono text-foreground">{formatDuration(elapsed)}</span> — the scanner reports no per-page progress, so MIRROR shows real elapsed time instead of an invented percentage.
          </p>
        </div>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3 text-xs text-muted-foreground transition hover:border-critical/40 hover:text-critical"
          >
            <X className="size-3.5" /> Cancel and stop waiting
          </button>
        )}
      </div>

      <ol className="mt-5 space-y-2.5">
        {PHASES.map((entry, index) => {
          const state = index < activeIndex ? "done" : index === activeIndex ? "active" : "pending";
          return (
            <li key={entry.id} className="flex items-start gap-3 rounded-lg border border-border/70 bg-background/50 px-3.5 py-3">
              <span className="mt-0.5 shrink-0">
                {state === "done" ? (
                  <span className="flex size-4 items-center justify-center rounded-full bg-success/15 text-success">✓</span>
                ) : state === "active" ? (
                  <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
                ) : (
                  <CircleDot className="size-4 text-muted-foreground/50" />
                )}
              </span>
              <span className="min-w-0">
                <span className={`block text-xs font-medium ${state === "pending" ? "text-muted-foreground" : ""}`}>{entry.label}</span>
                <span className="mt-1 block text-[10px] leading-5 text-muted-foreground">{entry.detail}</span>
              </span>
              {state === "active" && <span className="ml-auto shrink-0 font-mono text-[9px] text-primary">working</span>}
            </li>
          );
        })}
      </ol>

      <div className="mt-5 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {facts.map((fact) => (
          <div key={fact.label} className="rounded-lg border border-border bg-background/50 px-3 py-2.5">
            <p className="text-[9px] uppercase tracking-[0.12em] text-muted-foreground">{fact.label}</p>
            <p className="mt-1 truncate font-mono text-[11px]">{fact.value}</p>
          </div>
        ))}
      </div>

      <p className="mt-4 flex items-start gap-2 rounded-lg border border-primary/15 bg-primary/5 px-3 py-2.5 text-[10px] leading-5 text-muted-foreground">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" />
        The scanner is bound to loopback and enforces its own request limit, single-slot lock and deadline. Only approved targets and the reviewed demonstration fixtures can be reached.
      </p>
    </section>
  );
}
