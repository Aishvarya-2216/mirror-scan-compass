import { createFileRoute, Link } from "@tanstack/react-router";
import { Activity, ArrowRight, ArrowUpRight, Clock3, CircleCheck, CircleX, Code2, ExternalLink, Layers3, MousePointer2, ScanLine, ShieldAlert } from "lucide-react";

import { AppShell, MetricCard, PageHeading, SectionLabel } from "@/components/mirror-ui";

const recentScans = [
  { site: "https://atlas-shop.demo", time: "8 min ago", issues: 4, status: "Complete", device: "Desktop + mobile" },
  { site: "https://northstar.app", time: "Yesterday, 4:42 PM", issues: 2, status: "Complete", device: "Desktop" },
  { site: "https://gather.studio", time: "Yesterday, 10:18 AM", issues: 0, status: "Complete", device: "Mobile" },
  { site: "https://frame.work", time: "Dec 09, 2:30 PM", issues: 6, status: "Needs review", device: "Desktop + mobile" },
];

const activityBars = [
  { day: "Mon", height: 47, high: 12, med: 20, low: 15 },
  { day: "Tue", height: 66, high: 18, med: 28, low: 20 },
  { day: "Wed", height: 54, high: 8, med: 26, low: 20 },
  { day: "Thu", height: 78, high: 24, med: 30, low: 24 },
  { day: "Fri", height: 62, high: 16, med: 24, low: 22 },
  { day: "Sat", height: 35, high: 8, med: 15, low: 12 },
  { day: "Sun", height: 58, high: 12, med: 25, low: 21 },
];

export const Route = createFileRoute("/dashboard")({
  component: DashboardPage,
  head: () => ({
    meta: [
      { title: "Overview — MIRROR" },
      { name: "description", content: "Review MIRROR's sample website testing activity, findings, and recent scans." },
      { property: "og:title", content: "Overview — MIRROR" },
      { property: "og:description", content: "Review MIRROR's sample website testing activity, findings, and recent scans." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

function DashboardPage() {
  return (
    <AppShell active="dashboard">
      <PageHeading
        eyebrow="Tuesday, December 10, 2026"
        title="Overview"
        description="A quick read on the paths you’ve explored and the rough edges you’ve found."
        action={<Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110"><ScanLine className="size-4" /> New scan</Link>}
      />
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Sample scan metrics">
        <MetricCard label="Total scans" value="18" note="sample" icon={<ScanLine className="size-4" />} />
        <MetricCard label="Findings discovered" value="46" note="across 12 sites" tone="warning" icon={<ShieldAlert className="size-4" />} />
        <MetricCard label="Test pass rate" value="94.2%" note="sample suite" tone="success" icon={<CircleCheck className="size-4" />} />
        <MetricCard label="Avg. scan duration" value="2m 18s" note="sample" tone="critical" icon={<Clock3 className="size-4" />} />
      </section>

      <section className="mt-7 grid gap-4 xl:grid-cols-[1.55fr_0.85fr]">
        <article className="rounded-xl border border-border bg-card/65 p-4 sm:p-5">
          <SectionLabel trailing={<span className="font-mono text-[10px] text-muted-foreground">LAST 7 DAYS · DEMO</span>}>Scan activity</SectionLabel>
          <div className="flex h-[200px] items-end justify-between gap-3 border-b border-l border-border/80 px-3 pb-0 pt-3 sm:h-[220px] sm:px-6">
            {activityBars.map((bar) => (
              <div key={bar.day} className="flex h-full flex-1 flex-col items-center justify-end gap-2">
                <div className="flex w-full max-w-10 flex-col justify-end overflow-hidden rounded-t-md border border-border/50 bg-background" style={{ height: `${bar.height}%` }} title={`${bar.high + bar.med + bar.low} sample issues`}>
                  <div style={{ height: `${(bar.high / (bar.high + bar.med + bar.low)) * 100}%` }} className="bg-critical/80" />
                  <div style={{ height: `${(bar.med / (bar.high + bar.med + bar.low)) * 100}%` }} className="bg-warning/80" />
                  <div style={{ height: `${(bar.low / (bar.high + bar.med + bar.low)) * 100}%` }} className="bg-primary/80" />
                </div>
                <span className="mb-2 font-mono text-[9px] text-muted-foreground">{bar.day}</span>
              </div>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-[10px] text-muted-foreground">
            <span className="flex items-center gap-1.5"><i className="size-2 rounded-sm bg-critical" /> High severity</span><span className="flex items-center gap-1.5"><i className="size-2 rounded-sm bg-warning" /> Medium</span><span className="flex items-center gap-1.5"><i className="size-2 rounded-sm bg-primary" /> Low</span>
          </div>
        </article>

        <article className="rounded-xl border border-border bg-card/65 p-4 sm:p-5">
          <SectionLabel trailing={<button aria-label="More severity details" className="text-muted-foreground hover:text-foreground"><ArrowUpRight className="size-4" /></button>}>Finding severity</SectionLabel>
          <div className="mt-8 flex items-center justify-center gap-7">
            <div className="relative flex size-[138px] items-center justify-center rounded-full" style={{ background: "conic-gradient(var(--critical) 0deg 70deg, var(--warning) 70deg 218deg, var(--primary) 218deg 330deg, var(--border) 330deg 360deg)" }}>
              <div className="flex size-[104px] flex-col items-center justify-center rounded-full bg-card"><span className="font-mono text-2xl font-medium">46</span><span className="mt-0.5 text-[9px] text-muted-foreground">sample findings</span></div>
            </div>
            <div className="space-y-4">
              <SeverityLine color="bg-critical" label="High" count="9" />
              <SeverityLine color="bg-warning" label="Medium" count="21" />
              <SeverityLine color="bg-primary" label="Low" count="16" />
            </div>
          </div>
          <div className="mt-7 border-t border-border pt-4"><div className="flex items-center justify-between text-xs"><span className="text-muted-foreground">Most common issue</span><span className="font-medium">Form feedback</span></div><div className="mt-2 flex items-center justify-between text-[10px]"><span className="text-muted-foreground">Found in 5 sample journeys</span><span className="font-mono text-warning">MEDIUM</span></div></div>
        </article>
      </section>

      <section className="mt-8">
        <SectionLabel trailing={<Link to="/results" className="inline-flex items-center gap-1 text-xs text-muted-foreground transition hover:text-foreground">View all <ArrowRight className="size-3.5" /></Link>}>Recent scans <span className="ml-1 font-mono text-[10px] font-normal text-muted-foreground">SAMPLE DATA</span></SectionLabel>
        <div className="overflow-hidden rounded-xl border border-border bg-card/55">
          <div className="hidden grid-cols-[minmax(0,1.6fr)_1fr_0.7fr_0.7fr_auto] gap-3 border-b border-border bg-secondary/25 px-5 py-3 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground md:grid"><span>Site</span><span>Last run</span><span>Findings</span><span>Coverage</span><span /></div>
          {recentScans.map((scan, index) => (
            <Link key={scan.site} to="/results" search={{ site: scan.site }} className={`grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 px-4 py-4 transition hover:bg-secondary/25 sm:px-5 md:grid-cols-[minmax(0,1.6fr)_1fr_0.7fr_0.7fr_auto] ${index < recentScans.length - 1 ? "border-b border-border/70" : ""}`}>
              <div className="min-w-0"><div className="flex items-center gap-2"><span className="status-dot bg-success" /><span className="truncate text-sm font-medium">{scan.site.replace("https://", "")}</span></div><span className="ml-[18px] mt-1 block text-[10px] text-muted-foreground md:hidden">{scan.time} · {scan.device}</span></div>
              <span className="hidden text-xs text-muted-foreground md:block">{scan.time}</span>
              <span className="flex items-center gap-1.5 text-xs"><span className={scan.issues > 0 ? "text-warning" : "text-success"}>{scan.issues > 0 ? <CircleX className="size-3.5" /> : <CircleCheck className="size-3.5" />}</span>{scan.issues} <span className="text-muted-foreground">found</span></span>
              <span className="hidden text-xs text-muted-foreground md:block">{scan.device}</span>
              <span className="hidden size-7 items-center justify-center rounded-md text-muted-foreground md:flex"><ExternalLink className="size-3.5" /></span>
            </Link>
          ))}
        </div>
        <p className="mt-3 text-[10px] text-muted-foreground">All dashboard activity above is illustrative sample content.</p>
      </section>

      <section className="mt-8 grid gap-3 md:grid-cols-3">
        <MiniInsight icon={<MousePointer2 className="size-4" />} label="Most explored behavior" value="Impatient user" />
        <MiniInsight icon={<Layers3 className="size-4" />} label="Pages mapped" value="128 sample paths" />
        <MiniInsight icon={<Code2 className="size-4" />} label="Test cases generated" value="32 sample tests" />
      </section>
    </AppShell>
  );
}

function SeverityLine({ color, label, count }: { color: string; label: string; count: string }) {
  return <div className="flex min-w-[110px] items-center gap-2 text-xs"><span className={`size-2 rounded-full ${color}`} /><span className="flex-1 text-muted-foreground">{label}</span><span className="font-mono font-medium">{count}</span></div>;
}

function MiniInsight({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return <div className="flex items-center gap-3 rounded-lg border border-border bg-card/45 px-4 py-3"><span className="flex size-8 items-center justify-center rounded-md bg-secondary text-muted-foreground">{icon}</span><div><p className="text-[10px] text-muted-foreground">{label}</p><p className="mt-1 text-xs font-medium">{value}</p></div></div>;
}