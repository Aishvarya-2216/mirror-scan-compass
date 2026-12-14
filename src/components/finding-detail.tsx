/**
 * One finding, rendered from the backend's `BugFinding`.
 *
 * Everything shown here is a field the detection engine produced. Where a field
 * is absent the section is omitted rather than filled with a plausible-looking
 * placeholder — an empty "reproduction steps" list would be a lie about the
 * evidence MIRROR actually has.
 *
 * The screenshot is a real viewport capture returned by the backend. It is
 * rendered only through `pngDataUrl`, and any link derived from scanned content
 * goes through `safeExternalHref`, because both are attacker-controlled.
 */

import { Bug, CircleAlert, ExternalLink, ImageOff, ListOrdered, Network, Shield, TerminalSquare, Wrench } from "lucide-react";

import { ConfidenceBadge, KeyValueRow, SeverityBadge, VerificationBadge } from "./mirror-bits";
import { categoryLabel, collectFailedRequests, collectJavascriptErrors, pngDataUrl, safeExternalHref } from "@/lib/mirror-format";
import type { BugFinding, PageObservation } from "@/lib/mirror-contracts";

export interface FindingDetailProps {
  bug: BugFinding;
  /** The page observation the finding belongs to, when the crawl captured one. */
  page?: PageObservation | undefined;
  /** Base64 viewport capture for the affected page, if the run captured one. */
  screenshot?: string | null;
  screenshotCaption?: string;
}

export function FindingDetail({ bug, page, screenshot, screenshotCaption }: FindingDetailProps) {
  const href = safeExternalHref(bug.url);
  const image = pngDataUrl(screenshot ?? null);
  const jsErrors = page ? collectJavascriptErrors([page]) : [];
  const failedRequests = page ? collectFailedRequests([page]) : [];
  const { width, height } = bug.viewport;

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={bug.severity} />
        <VerificationBadge verification={bug.verification} />
        <ConfidenceBadge confidence={bug.confidence} />
        <span className="rounded border border-border bg-secondary px-2 py-0.5 font-mono text-[9px] text-muted-foreground">{categoryLabel(bug.category)}</span>
      </div>

      <h3 className="mt-3.5 text-base font-semibold tracking-tight">{bug.title}</h3>
      <p className="mt-2 text-xs leading-6 text-muted-foreground">{bug.description}</p>

      <div className="mt-4">
        <KeyValueRow
          label="Page"
          mono
          value={
            href ? (
              <a href={href} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-primary hover:underline">
                {bug.url} <ExternalLink className="size-3" />
              </a>
            ) : (
              bug.url
            )
          }
        />
        <KeyValueRow label="Found by" value={`${bug.persona}${bug.personas.length > 1 ? ` (+${bug.personas.length - 1} more)` : ""} · ${bug.device}`} />
        <KeyValueRow label="Viewport" value={width && height ? `${width} × ${height}` : "not recorded"} mono />
        {bug.occurrences > 1 && <KeyValueRow label="Occurrences" value={String(bug.occurrences)} mono />}
        {bug.fingerprint && <KeyValueRow label="Fingerprint" value={bug.fingerprint.slice(0, 24)} mono />}
      </div>

      {(bug.expected || bug.actual) && (
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          <div className="rounded-lg border border-border bg-background/60 p-3">
            <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><Shield className="size-3" /> Expected</p>
            <p className="mt-1.5 text-[11px] leading-5">{bug.expected ?? "—"}</p>
          </div>
          <div className="rounded-lg border border-border bg-background/60 p-3">
            <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><CircleAlert className="size-3" /> Actual</p>
            <p className="mt-1.5 text-[11px] leading-5">{bug.actual ?? "—"}</p>
          </div>
        </div>
      )}

      {bug.repro_steps.length > 0 && (
        <div className="mt-4">
          <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><ListOrdered className="size-3" /> Reproduction steps</p>
          <ol className="mt-2 space-y-1.5">
            {bug.repro_steps.map((step) => (
              <li key={step.index} className="flex items-start gap-2 text-[11px] leading-5">
                <span className="mt-0.5 font-mono text-[9px] text-primary">{String(step.index).padStart(2, "0")}</span>
                <span className="min-w-0">
                  {step.action}
                  {step.actual && <span className="ml-1 text-muted-foreground">→ {step.actual}</span>}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {bug.evidence.length > 0 && (
        <div className="mt-4">
          <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><Bug className="size-3" /> Evidence</p>
          <ul className="mt-2 space-y-1.5">
            {bug.evidence.map((item, index) => (
              <li key={`${item.kind}-${index}`} className="rounded-lg border border-border bg-background/60 px-3 py-2">
                <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-primary">{item.kind}</span>
                <p className="mt-1 break-words text-[11px] leading-5">{item.summary}</p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {jsErrors.length > 0 && (
        <div className="mt-4">
          <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><TerminalSquare className="size-3" /> JavaScript errors observed</p>
          <div className="mt-2 space-y-1.5">
            {jsErrors.map((entry) => (
              <p
                key={entry.message}
                className="break-words rounded-lg border border-border bg-background px-3 py-2 font-mono text-[9px] leading-5 text-critical"
              >
                {entry.message}
              </p>
            ))}
          </div>
        </div>
      )}

      {failedRequests.length > 0 && (
        <div className="mt-4">
          <p className="flex items-center gap-1.5 text-[10px] font-medium text-muted-foreground"><Network className="size-3" /> Network failures observed</p>
          <ul className="mt-2 space-y-1.5">
            {failedRequests.map((request) => (
              <li key={`${request.method}-${request.url}`} className="break-words rounded-lg border border-border bg-background/60 px-3 py-2 font-mono text-[9px] leading-5">
                <span className="text-critical">{request.status_code ?? request.error ?? "failed"}</span> {request.method} {request.url}
              </li>
            ))}
          </ul>
        </div>
      )}

      {bug.remediation && (
        <div className="mt-4 rounded-lg border border-primary/20 bg-primary/5 p-3.5">
          <p className="flex items-center gap-1.5 text-[10px] font-medium text-primary"><Wrench className="size-3" /> Suggested remediation</p>
          <p className="mt-1.5 text-[11px] leading-5 text-muted-foreground">{bug.remediation}</p>
        </div>
      )}

      <div className="mt-4">
        <p className="text-[10px] font-medium text-muted-foreground">Viewport capture</p>
        {image ? (
          <figure className="mt-2 overflow-hidden rounded-lg border border-border bg-background">
            <img src={image} alt={`Viewport capture of ${bug.url}`} className="w-full" />
            <figcaption className="border-t border-border px-3 py-2 text-[9px] text-muted-foreground">{screenshotCaption ?? "Captured by the scanner during this run."}</figcaption>
          </figure>
        ) : (
          <p className="mt-2 flex items-center gap-2 rounded-lg border border-dashed border-border px-3 py-2.5 text-[10px] text-muted-foreground">
            <ImageOff className="size-3.5" /> No screenshot for this run. Enable captures in the scan configuration, or the crawl did not reach this page.
          </p>
        )}
      </div>
    </div>
  );
}
