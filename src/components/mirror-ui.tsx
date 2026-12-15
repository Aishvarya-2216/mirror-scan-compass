import type { ReactNode } from "react";
import { MirrorSpotlight, ShineBorder } from "./finish/metal";
import { Link } from "@tanstack/react-router";
import {
  Activity,
  ArrowUpRight,
  ChevronRight,
  CircleHelp,
  LayoutDashboard,
  Plus,
  RefreshCw,
  ScanLine,
} from "lucide-react";

import { useBackendStatus, type BackendStatus } from "@/lib/mirror-hooks";
import { assetUrl } from "@/lib/asset";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link to="/" className="brand" aria-label="MIRROR home">
      <span className="brand-mark">
        <img src={assetUrl("mirror.svg")} alt="" width="44" height="38" />
      </span>
      {!compact && (
        <img className="wordmark" src={assetUrl("mirror-wordmark.svg")} alt="MIRROR" width="113" height="16" />
      )}
    </Link>
  );
}

export type AppSection = "dashboard" | "new-scan" | "results";

export function AppShell({ active, children }: { active: AppSection; children: ReactNode }) {
  const activeLabel =
    active === "dashboard" ? "Overview" : active === "new-scan" ? "New scan" : "Scan results";
  const status = useBackendStatus();
  const banner = bannerCopy(status);
  const navClass = (section: AppSection) =>
    `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${active === section ? "bg-primary/10 text-foreground" : "text-muted-foreground hover:bg-secondary/70 hover:text-foreground"}`;

  return (
    <div className="workspace min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[238px] flex-col border-r border-border bg-sidebar px-4 py-5 lg:flex">
        <div className="mb-10 px-3 pt-1">
          <Brand />
        </div>
        <div className="mb-2 px-3 font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground/70">
          Workspace
        </div>
        <nav className="space-y-1" aria-label="Workspace navigation">
          <Link to="/dashboard" className={navClass("dashboard")}>
            <LayoutDashboard className="size-4" /> Overview
          </Link>
          <Link to="/scan/new" search={{ url: undefined }} className={navClass("new-scan")}>
            <Plus className="size-4" /> New scan
          </Link>
          <Link to="/results" className={navClass("results")}>
            <ScanLine className="size-4" /> Scan results
          </Link>
        </nav>
        <div className="relative mt-auto rounded-xl border border-border bg-card/70 p-3.5">
          <ShineBorder />
          <div className="flex items-center gap-2">
            <span className={`status-dot ${banner.dot}`} />
            <span className="text-xs font-medium">{banner.title}</span>
          </div>
          <p className="mt-2 text-[11px] leading-5 text-muted-foreground">{banner.detail}</p>
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-3 font-mono text-[9px] text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <Activity className="size-3" /> LOCAL WORKSPACE
            </span>
            <button
              type="button"
              onClick={status.refresh}
              disabled={status.state === "checking"}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition hover:text-foreground disabled:opacity-50"
            >
              <RefreshCw
                className={`size-3 ${status.state === "checking" ? "animate-spin" : ""}`}
              />{" "}
              RE-CHECK
            </button>
          </div>
        </div>
      </aside>

      <div className="min-h-screen lg:pl-[238px]">
        <header className="sticky top-0 z-20 flex h-[68px] items-center justify-between border-b border-border bg-background/90 px-4 backdrop-blur-md sm:px-7 lg:px-9">
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <span className="lg:hidden">
              <Brand />
            </span>
            <span className="hidden lg:inline">MIRROR</span>
            <ChevronRight className="hidden size-3.5 lg:block" />
            <span className="hidden text-foreground sm:inline">{activeLabel}</span>
          </div>
          <div className="flex items-center gap-2.5 sm:gap-4">
            <Link
              to="/scan/new"
              search={{ url: undefined }}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground transition hover:brightness-110 sm:px-3.5 sm:text-sm"
            >
              <Plus className="size-4" />
              <span className="hidden sm:inline">New scan</span>
              <span className="sm:hidden">Scan</span>
            </Link>
            <span className="hidden h-6 w-px bg-border sm:block" />
            <Link
              to="/"
              hash="how-it-works"
              aria-label="How MIRROR works"
              className="flex size-9 items-center justify-center rounded-full border border-border bg-secondary text-muted-foreground hover:text-foreground"
            >
              <CircleHelp className="size-4" />
            </Link>
          </div>
        </header>
        <nav
          className="grid grid-cols-3 gap-1 border-b border-border bg-card/40 px-4 py-2 lg:hidden"
          aria-label="Mobile workspace navigation"
        >
          <Link
            to="/dashboard"
            className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "dashboard" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}
          >
            <LayoutDashboard className="size-3.5" /> Overview
          </Link>
          <Link
            to="/scan/new"
            search={{ url: undefined }}
            className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "new-scan" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}
          >
            <Plus className="size-3.5" /> New scan
          </Link>
          <Link
            to="/results"
            className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "results" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}
          >
            <ScanLine className="size-3.5" /> Results
          </Link>
        </nav>
        <main className="workspace-page mx-auto max-w-[1440px] px-4 pb-14 pt-6 sm:px-7 sm:pt-8 lg:px-9 lg:pt-9">
          <div
            className={`mb-7 flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-lg border px-3.5 py-2.5 sm:px-4 ${banner.tone}`}
            aria-live="polite"
          >
            <div className="flex items-center gap-2 text-xs">
              <span className={`status-dot ${banner.dot}`} />
              <span className="font-medium text-foreground">{banner.title}</span>
              <span className="hidden text-muted-foreground sm:inline">·</span>
              <span className="text-muted-foreground">{banner.banner}</span>
            </div>
            <Link
              to="/"
              className="inline-flex items-center gap-1 text-[10px] font-medium text-muted-foreground transition hover:text-foreground"
            >
              About the demo <ArrowUpRight className="size-3" />
            </Link>
          </div>
          {children}
        </main>
      </div>
    </div>
  );
}

interface BannerCopy {
  tone: string;
  dot: string;
  title: string;
  /** Short line for the top banner. */
  banner: string;
  /** Longer line for the sidebar card. */
  detail: string;
}

/**
 * The workspace reports the scanner's real reachability. `useBackendStatus`
 * probes `GET /health` through the server function, and an unreachable scanner
 * is shown as unreachable — there is no "demo workspace" state that hides it.
 */
function bannerCopy(status: BackendStatus): BannerCopy {
  if (status.state === "checking") {
    return {
      tone: "border-border bg-card/50",
      dot: "bg-primary/60",
      title: "Checking the local scanner",
      banner: "Asking the loopback service for its health.",
      detail: "Asking the local scanner for its health. A scan cannot start until it answers.",
    };
  }
  if (status.state === "offline") {
    return {
      tone: "border-critical/25 bg-critical/5",
      dot: "bg-critical",
      title: "Scanner offline",
      banner: status.error?.message ?? "The local service did not respond.",
      detail:
        "The local FastAPI service is not reachable, so no scan can start. Start it, then re-check. Sample data views stay available.",
    };
  }
  return {
    tone: "border-success/20 bg-success/5",
    dot: "bg-success",
    title: "Local scanner online",
    banner:
      "Requests reach it through a server function — the browser never contacts the scanner directly.",
    detail:
      "The local scanner answered. Requests are built server-side, and live scans are limited to an origin the operator approved.",
  };
}

export function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="mb-7 flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
      <div>
        {eyebrow && (
          <p className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em] text-primary">
            {eyebrow}
          </p>
        )}
        <h1 className="text-2xl font-semibold tracking-[-0.04em] sm:text-[32px]">{title}</h1>
        {description && (
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

export function SectionLabel({
  children,
  trailing,
}: {
  children: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <div className="mb-4 flex items-center justify-between gap-3">
      <h2 className="text-sm font-semibold tracking-tight">{children}</h2>
      {trailing}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  note,
  icon,
  tone = "primary",
}: {
  label: string;
  value: string;
  note: string;
  icon: ReactNode;
  tone?: "primary" | "success" | "warning" | "critical";
}) {
  const toneClass =
    tone === "success"
      ? "bg-success/10 text-success"
      : tone === "warning"
        ? "bg-warning/10 text-warning"
        : tone === "critical"
          ? "bg-critical/10 text-critical"
          : "bg-primary/10 text-primary";
  return (
    <div className="metric-card rounded-xl border border-border bg-card/65 p-4 sm:p-5">
      <MirrorSpotlight />
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">{label}</p>
        <span className={`flex size-8 items-center justify-center rounded-lg ${toneClass}`}>
          {icon}
        </span>
      </div>
      <div className="mt-4 flex items-baseline gap-2">
        <p className="font-mono text-[26px] font-medium tracking-tight sm:text-[30px]">{value}</p>
        <span className="text-[10px] text-muted-foreground">{note}</span>
      </div>
    </div>
  );
}
