import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { Activity, ArrowUpRight, Boxes, ChevronRight, CircleHelp, LayoutDashboard, Plus, ScanLine, Settings2 } from "lucide-react";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link to="/" className="inline-flex items-center gap-2.5" aria-label="MIRROR home">
      <span className="brand-mark flex size-8 items-center justify-center rounded-[10px] bg-primary/10 text-primary">
        <svg viewBox="0 0 24 24" className="size-[19px]" fill="none" aria-hidden="true">
          <path d="M4 5.5h5.3L12 9l2.7-3.5H20v13h-5.3L12 15l-2.7 3.5H4v-13Z" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
          <path d="M12 9v6" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      </span>
      {!compact && <span className="text-[15px] font-semibold tracking-[0.16em]">MIRROR</span>}
    </Link>
  );
}

export type AppSection = "dashboard" | "new-scan" | "results";

export function AppShell({ active, children }: { active: AppSection; children: ReactNode }) {
  const activeLabel = active === "dashboard" ? "Overview" : active === "new-scan" ? "New scan" : "Scan results";
  const navClass = (section: AppSection) =>
    `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${active === section ? "bg-primary/10 text-foreground" : "text-muted-foreground hover:bg-secondary/70 hover:text-foreground"}`;

  return (
    <div className="min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[238px] flex-col border-r border-border bg-sidebar px-4 py-5 lg:flex">
        <div className="mb-10 flex items-center justify-between px-1"><Brand /><button aria-label="Workspace settings" className="rounded-md p-1.5 text-muted-foreground transition hover:bg-secondary hover:text-foreground"><Settings2 className="size-4" /></button></div>
        <div className="mb-2 px-3 font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground/70">Workspace</div>
        <nav className="space-y-1" aria-label="Workspace navigation">
          <Link to="/dashboard" className={navClass("dashboard")}><LayoutDashboard className="size-4" /> Overview</Link>
          <Link to="/scan/new" search={{ url: undefined }} className={navClass("new-scan")}><Plus className="size-4" /> New scan <span className="ml-auto rounded bg-primary/15 px-1.5 py-0.5 font-mono text-[9px] text-primary">⌘K</span></Link>
          <Link to="/results" className={navClass("results")}><ScanLine className="size-4" /> Scan results</Link>
        </nav>
        <div className="mt-8 border-t border-border pt-6">
          <div className="mb-2 px-3 font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground/70">Workspace</div>
          <button className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm text-muted-foreground transition hover:bg-secondary/70 hover:text-foreground"><Boxes className="size-4" /> All projects <ChevronRight className="ml-auto size-3.5" /></button>
        </div>
        <div className="mt-auto rounded-xl border border-border bg-card/70 p-3.5">
          <div className="flex items-center gap-2"><span className="status-dot bg-warning" /><span className="text-xs font-medium">Demo workspace</span></div>
          <p className="mt-2 text-[11px] leading-5 text-muted-foreground">Sample activity only. Live website testing is not connected.</p>
          <div className="mt-3 flex items-center gap-1.5 border-t border-border pt-3 font-mono text-[9px] text-muted-foreground"><Activity className="size-3" /> PREVIEW ENVIRONMENT</div>
        </div>
        <button className="mt-4 flex items-center gap-2 px-3 py-2 text-xs text-muted-foreground transition hover:text-foreground"><CircleHelp className="size-3.5" /> Help & feedback</button>
      </aside>

      <div className="min-h-screen lg:pl-[238px]">
        <header className="sticky top-0 z-20 flex h-[68px] items-center justify-between border-b border-border bg-background/90 px-4 backdrop-blur-md sm:px-7 lg:px-9">
          <div className="flex items-center gap-2 text-sm text-muted-foreground"><span className="lg:hidden"><Brand /></span><span className="hidden lg:inline">MIRROR</span><ChevronRight className="hidden size-3.5 lg:block" /><span className="hidden text-foreground sm:inline">{activeLabel}</span></div>
          <div className="flex items-center gap-2.5 sm:gap-4">
            <Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground transition hover:brightness-110 sm:px-3.5 sm:text-sm"><Plus className="size-4" /><span className="hidden sm:inline">New scan</span><span className="sm:hidden">Scan</span></Link>
            <span className="hidden h-6 w-px bg-border sm:block" />
            <button aria-label="Account menu" className="flex size-8 items-center justify-center rounded-full border border-border bg-secondary text-[10px] font-semibold tracking-wide">AM</button>
          </div>
        </header>
        <nav className="grid grid-cols-3 gap-1 border-b border-border bg-card/40 px-4 py-2 lg:hidden" aria-label="Mobile workspace navigation">
          <Link to="/dashboard" className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "dashboard" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}><LayoutDashboard className="size-3.5" /> Overview</Link>
          <Link to="/scan/new" search={{ url: undefined }} className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "new-scan" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}><Plus className="size-3.5" /> New scan</Link>
          <Link to="/results" className={`flex items-center justify-center gap-2 rounded-md px-2 py-2 text-xs ${active === "results" ? "bg-primary/10 text-foreground" : "text-muted-foreground"}`}><ScanLine className="size-3.5" /> Results</Link>
        </nav>
        <main className="mx-auto max-w-[1440px] px-4 pb-14 pt-6 sm:px-7 sm:pt-8 lg:px-9 lg:pt-9">
          <div className="mb-7 flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-lg border border-warning/20 bg-warning/5 px-3.5 py-2.5 sm:px-4">
            <div className="flex items-center gap-2 text-xs"><span className="status-dot bg-warning" /><span className="font-medium text-foreground">Sample workspace</span><span className="hidden text-muted-foreground sm:inline">·</span><span className="text-muted-foreground">These screens use mock data. No live scans are running.</span></div>
            <Link to="/" className="inline-flex items-center gap-1 text-[10px] font-medium text-muted-foreground transition hover:text-foreground">About the demo <ArrowUpRight className="size-3" /></Link>
          </div>
          {children}
        </main>
      </div>
    </div>
  );
}

export function PageHeading({ eyebrow, title, description, action }: { eyebrow?: string; title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
      <div>
        {eyebrow && <p className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em] text-primary">{eyebrow}</p>}
        <h1 className="text-2xl font-semibold tracking-[-0.04em] sm:text-[32px]">{title}</h1>
        {description && <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function SectionLabel({ children, trailing }: { children: ReactNode; trailing?: ReactNode }) {
  return <div className="mb-4 flex items-center justify-between gap-3"><h2 className="text-sm font-semibold tracking-tight">{children}</h2>{trailing}</div>;
}

export function MetricCard({ label, value, note, icon, tone = "primary" }: { label: string; value: string; note: string; icon: ReactNode; tone?: "primary" | "success" | "warning" | "critical" }) {
  const toneClass = tone === "success" ? "bg-success/10 text-success" : tone === "warning" ? "bg-warning/10 text-warning" : tone === "critical" ? "bg-critical/10 text-critical" : "bg-primary/10 text-primary";
  return (
    <div className="rounded-xl border border-border bg-card/65 p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2"><p className="text-xs text-muted-foreground">{label}</p><span className={`flex size-8 items-center justify-center rounded-lg ${toneClass}`}>{icon}</span></div>
      <div className="mt-4 flex items-baseline gap-2"><p className="font-mono text-[26px] font-medium tracking-tight sm:text-[30px]">{value}</p><span className="text-[10px] text-muted-foreground">{note}</span></div>
    </div>
  );
}