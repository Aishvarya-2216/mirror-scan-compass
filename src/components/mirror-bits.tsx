/**
 * Small presentational pieces shared by the live and demo views.
 *
 * They are deliberately dumb: each one takes the value the backend reported (or
 * `null`) and renders it. No component in this file invents a percentage, a
 * count or a status.
 */

import { useState, type ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  Clipboard,
  CloudOff,
  Download,
  Loader2,
  RotateCcw,
  WifiOff,
} from "lucide-react";

import type { ApiError } from "@/lib/mirror-backend";
import { confidenceLabel, severityClass, severityLabel, verificationLabel } from "@/lib/mirror-format";
import type { Confidence, Severity, Verification } from "@/lib/mirror-contracts";

export function Pill({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.08em] ${className}`}>
      {children}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <Pill className={severityClass(severity)}>{severityLabel(severity)}</Pill>;
}

export function VerificationBadge({ verification }: { verification: Verification }) {
  const className = verification === "confirmed" ? "border-success/25 bg-success/10 text-success" : "border-warning/25 bg-warning/10 text-warning";
  return <Pill className={className}>{verificationLabel(verification)}</Pill>;
}

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const className = confidence === "high" ? "border-border bg-secondary text-foreground" : confidence === "medium" ? "border-border bg-secondary text-muted-foreground" : "border-warning/25 bg-warning/10 text-warning";
  return <Pill className={className}>{confidenceLabel(confidence)}</Pill>;
}

/** Marks content that did not come from a scan. */
export function DemoDataBadge({ className = "" }: { className?: string }) {
  return <Pill className={`border-primary/25 bg-primary/10 text-primary ${className}`}>Demo data</Pill>;
}

export function LiveBadge({ label = "Live scan" }: { label?: string }) {
  return (
    <Pill className="border-success/25 bg-success/10 text-success">
      <span className="status-dot bg-success" />
      {label}
    </Pill>
  );
}

export function SectionCard({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`min-w-0 rounded-xl border border-border bg-card/60 ${className}`}>{children}</section>;
}

export function EmptyState({ icon, title, description, action }: { icon: ReactNode; title: string; description: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card/40 px-6 py-12 text-center">
      <span className="flex size-10 items-center justify-center rounded-lg bg-secondary text-muted-foreground">{icon}</span>
      <p className="mt-4 text-sm font-semibold">{title}</p>
      <p className="mt-2 max-w-md text-xs leading-5 text-muted-foreground">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function LoadingBlock({ label, hint }: { label: string; hint?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex flex-col items-center justify-center rounded-xl border border-border bg-card/50 px-6 py-12 text-center">
      <Loader2 className="size-5 animate-spin text-primary" aria-hidden="true" />
      <p className="mt-4 text-sm font-medium">{label}</p>
      {hint && <p className="mt-2 max-w-md text-xs leading-5 text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function InlineSpinner({ className = "" }: { className?: string }) {
  return <Loader2 className={`size-3.5 animate-spin ${className}`} aria-hidden="true" />;
}

/**
 * Render a failure with the specific meaning of the failure. `ApiError.kind` is
 * set by the adapter, so "offline" and "not approved" never look the same.
 */
export function ErrorNotice({ error, onRetry, className = "" }: { error: ApiError; onRetry?: () => void; className?: string }) {
  const icon = error.kind === "offline" ? <WifiOff className="size-4" /> : error.kind === "timeout" ? <CloudOff className="size-4" /> : <AlertTriangle className="size-4" />;
  const title =
    error.kind === "offline"
      ? "Scanner offline"
      : error.kind === "timeout"
        ? "Scanner timed out"
        : error.kind === "busy"
          ? "Scanner busy"
          : error.kind === "rejected"
            ? "Not permitted"
            : error.kind === "cancelled"
              ? "Cancelled"
              : "Scan failed";
  return (
    <div role="alert" className={`flex flex-wrap items-start gap-3 rounded-xl border border-warning/25 bg-warning/5 px-4 py-3.5 ${className}`}>
      <span className="mt-0.5 text-warning">{icon}</span>
      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold text-foreground">{title}</p>
        <p className="mt-1 text-[11px] leading-5 text-muted-foreground">{error.message}</p>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-[10px] text-muted-foreground transition hover:text-foreground">
          <RotateCcw className="size-3" /> Retry
        </button>
      )}
    </div>
  );
}

/** Copy-to-clipboard with a real "copied" confirmation and no silent failure. */
export function CopyButton({ text, label = "Copy", className = "" }: { text: string; label?: string; className?: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 2000);
  }

  return (
    <button
      type="button"
      onClick={() => void copy()}
      className={`inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-[10px] text-muted-foreground transition hover:text-foreground ${className}`}
    >
      {state === "copied" ? <Check className="size-3.5 text-success" /> : <Clipboard className="size-3.5" />}
      {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label}
    </button>
  );
}

/** Download generated artefacts (Playwright source, JSON export) client-side. */
export function DownloadButton({ filename, content, mime = "text/plain", label = "Download", className = "" }: { filename: string; content: string; mime?: string; label?: string; className?: string }) {
  function download() {
    const blob = new Blob([content], { type: `${mime};charset=utf-8` });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <button
      type="button"
      onClick={download}
      className={`inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-[10px] text-muted-foreground transition hover:text-foreground ${className}`}
    >
      <Download className="size-3.5" /> {label}
    </button>
  );
}

export function KeyValueRow({ label, value, mono = false }: { label: string; value: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border/60 py-2 last:border-b-0">
      <span className="text-[10px] uppercase tracking-[0.1em] text-muted-foreground">{label}</span>
      <span className={`min-w-0 break-words text-right text-[11px] text-foreground ${mono ? "font-mono" : ""}`}>{value}</span>
    </div>
  );
}

export function CodeBlock({ filename, code, meta }: { filename: string; code: string; meta?: string }) {
  return (
    <div className="min-w-0 max-w-full overflow-hidden rounded-lg border border-border bg-background">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 border-b border-border/70 px-3 py-2 font-mono text-[9px] text-muted-foreground [overflow-wrap:anywhere]">
        <span>{filename}</span>
        {meta && <span>{meta}</span>}
      </div>
      <div className="overflow-x-auto p-3.5">
        <pre className="whitespace-pre-wrap [overflow-wrap:anywhere] font-mono text-[10px] leading-6 text-foreground/85 sm:text-[11px]">
          <code>{code}</code>
        </pre>
      </div>
    </div>
  );
}
