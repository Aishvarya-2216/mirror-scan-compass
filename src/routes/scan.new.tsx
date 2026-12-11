import { useState, type FormEvent } from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { z } from "zod";
import { ArrowRight, Check, ChevronDown, CircleHelp, Clock3, Command, FileCode2, Laptop, LockKeyhole, MousePointer2, Smartphone, Sparkles, Wifi, Zap } from "lucide-react";

import { AppShell, PageHeading } from "@/components/mirror-ui";
import { canPreviewDemo, normalizeSiteUrl } from "@/lib/scan-validation";

const searchSchema = z.object({ url: z.string().optional() });

export const Route = createFileRoute("/scan/new")({
  validateSearch: searchSchema,
  component: NewScanPage,
  head: () => ({
    meta: [
      { title: "New scan — MIRROR" },
      { name: "description", content: "Configure a sample MIRROR website testing session. This preview does not run live scans." },
      { property: "og:title", content: "New scan — MIRROR" },
      { property: "og:description", content: "Configure a sample MIRROR website testing session. This preview does not run live scans." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

const behaviorOptions = [
  { name: "Normal", detail: "A typical first visit", icon: <MousePointer2 className="size-4" /> },
  { name: "Impatient", detail: "Fast clicks, little waiting", icon: <Zap className="size-4" /> },
  { name: "Confused", detail: "Unclear labels or flow", icon: <CircleHelp className="size-4" /> },
  { name: "Keyboard-only", detail: "Tab, enter, and escape", icon: <Command className="size-4" /> },
  { name: "Slow Network", detail: "Delayed or failed loads", icon: <Wifi className="size-4" /> },
];

const depthOptions = [
  { name: "Quick", subtitle: "Key pages", detail: "~2 min", icon: <Zap className="size-4" /> },
  { name: "Standard", subtitle: "Balanced coverage", detail: "~5 min", icon: <LayersIcon /> },
  { name: "Deep", subtitle: "Explore further", detail: "~12 min", icon: <Sparkles className="size-4" /> },
] as const;

function NewScanPage() {
  const search = Route.useSearch();
  const navigate = useNavigate();
  const [url, setUrl] = useState(search.url ?? "");
  const [devices, setDevices] = useState<string[]>(["Desktop"]);
  const [behaviors, setBehaviors] = useState<string[]>(["Normal"]);
  const [depth, setDepth] = useState("Standard");
  const [permissionConfirmed, setPermissionConfirmed] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const ready = canPreviewDemo(url, permissionConfirmed);

  function toggleValue(values: string[], value: string, setter: (next: string[]) => void) {
    setter(values.includes(value) ? values.filter((item) => item !== value) : [...values, value]);
  }

  function submitDemo(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    if (!ready) return;
    const site = normalizeSiteUrl(url);
    void navigate({ to: "/results", search: { site } });
  }

  return (
    <AppShell active="new-scan">
      <PageHeading eyebrow="SESSION CONFIGURATION" title="New scan" description="Shape a realistic test session. In this prototype, continuing opens sample results without contacting your website." />

      <form onSubmit={submitDemo} className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
        <div className="space-y-5">
          <section className="rounded-xl border border-border bg-card/60 p-5 sm:p-6">
            <div className="mb-5 flex items-center gap-3"><span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">01</span><div><h2 className="text-sm font-semibold">Website</h2><p className="mt-1 text-xs text-muted-foreground">Where should the sample journey begin?</p></div></div>
            <label htmlFor="scan-url" className="mb-2 block text-xs font-medium">Website URL</label>
            <div className="flex items-center gap-2 rounded-lg border border-input bg-background px-3 focus-within:border-primary/60 focus-within:ring-2 focus-within:ring-primary/10">
              <span className="font-mono text-xs text-muted-foreground">https://</span>
              <input id="scan-url" type="text" inputMode="url" autoComplete="url" value={url.replace(/^https?:\/\//i, "")} onChange={(event) => setUrl(event.target.value)} placeholder="your-site.com" className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-hidden placeholder:text-muted-foreground/60" />
              <ChevronDown className="size-3.5 rotate-[-90deg] text-muted-foreground" />
            </div>
            <p className="mt-2 flex items-center gap-1.5 text-[10px] text-muted-foreground"><LockKeyhole className="size-3" /> Your URL is only shown in this local demo. Nothing is sent to it.</p>
            {submitted && !canPreviewDemo(url, permissionConfirmed) && <p role="alert" className="mt-2 text-xs text-critical">Enter a valid website and confirm permission to continue.</p>}
          </section>

          <section className="rounded-xl border border-border bg-card/60 p-5 sm:p-6">
            <div className="mb-5 flex items-center gap-3"><span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">02</span><div><h2 className="text-sm font-semibold">Devices</h2><p className="mt-1 text-xs text-muted-foreground">Choose the viewports in your sample run.</p></div></div>
            <div className="grid gap-3 sm:grid-cols-2">
              <DeviceOption title="Desktop" description="1440 × 900 viewport" icon={<Laptop className="size-5" />} selected={devices.includes("Desktop")} onClick={() => toggleValue(devices, "Desktop", setDevices)} />
              <DeviceOption title="Mobile" description="390 × 844 viewport" icon={<Smartphone className="size-5" />} selected={devices.includes("Mobile")} onClick={() => toggleValue(devices, "Mobile", setDevices)} />
            </div>
            <p className="mt-3 text-[10px] text-muted-foreground">Select one or both viewports for your sample report.</p>
          </section>

          <section className="rounded-xl border border-border bg-card/60 p-5 sm:p-6">
            <div className="mb-5 flex items-center gap-3"><span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">03</span><div><h2 className="text-sm font-semibold">User behaviors</h2><p className="mt-1 text-xs text-muted-foreground">Mix the perspectives that matter to your product.</p></div></div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {behaviorOptions.map((option) => {
                const selected = behaviors.includes(option.name);
                return <button key={option.name} type="button" aria-pressed={selected} onClick={() => toggleValue(behaviors, option.name, setBehaviors)} className={`flex items-start gap-3 rounded-lg border p-3 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}><span className={`mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>{option.icon}</span><span className="min-w-0"><span className="block text-xs font-medium">{option.name}</span><span className="mt-1 block text-[10px] leading-4 text-muted-foreground">{option.detail}</span></span>{selected && <Check className="ml-auto size-3.5 shrink-0 text-primary" />}</button>;
              })}
            </div>
          </section>

          <section className="rounded-xl border border-border bg-card/60 p-5 sm:p-6">
            <div className="mb-5 flex items-center gap-3"><span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">04</span><div><h2 className="text-sm font-semibold">Scan depth</h2><p className="mt-1 text-xs text-muted-foreground">Set how far the sample report explores.</p></div></div>
            <div className="grid gap-2 sm:grid-cols-3">
              {depthOptions.map((option) => {
                const selected = depth === option.name;
                return <button key={option.name} type="button" aria-pressed={selected} onClick={() => setDepth(option.name)} className={`rounded-lg border p-3.5 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}><span className="flex items-center justify-between"><span className={`flex size-7 items-center justify-center rounded-md ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>{option.icon}</span><span className="font-mono text-[9px] text-muted-foreground">{option.detail}</span></span><span className="mt-3 block text-xs font-medium">{option.name}</span><span className="mt-1 block text-[10px] text-muted-foreground">{option.subtitle}</span></button>;
              })}
            </div>
          </section>
        </div>

        <aside className="space-y-4 xl:sticky xl:top-[92px]">
          <div className="rounded-xl border border-border bg-card/65 p-5">
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">Session summary</p>
            <div className="mt-4 space-y-3 text-xs">
              <SummaryLine icon={<FileCode2 className="size-3.5" />} label="Site" value={url ? normalizeSiteUrl(url).replace(/^https?:\/\//, "") : "Not set yet"} />
              <SummaryLine icon={<Laptop className="size-3.5" />} label="Devices" value={devices.length ? devices.join(" + ") : "None selected"} />
              <SummaryLine icon={<MousePointer2 className="size-3.5" />} label="Behaviors" value={behaviors.length ? `${behaviors.length} selected` : "None selected"} />
              <SummaryLine icon={<Clock3 className="size-3.5" />} label="Depth" value={depth} />
            </div>
            <div className="my-5 border-t border-border" />
            <button type="submit" disabled={!ready || devices.length === 0} className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45">Open sample results <ArrowRight className="size-4" /></button>
            <p className="mt-3 text-center text-[10px] leading-4 text-muted-foreground">This only opens a prefilled demo report.<br />No live scan will run.</p>
          </div>

          <label className={`flex cursor-pointer gap-3 rounded-xl border p-4 transition ${permissionConfirmed ? "border-success/35 bg-success/5" : "border-border bg-card/40 hover:border-primary/25"}`}>
            <input type="checkbox" checked={permissionConfirmed} onChange={(event) => setPermissionConfirmed(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--primary)]" />
            <span><span className="block text-xs font-medium">Permission confirmed</span><span className="mt-1 block text-[10px] leading-4 text-muted-foreground">I own this website or have explicit permission to test it.</span></span>
          </label>

          <div className="rounded-xl border border-primary/15 bg-primary/5 p-4">
            <div className="flex items-center gap-2 text-xs font-medium"><Sparkles className="size-3.5 text-primary" /> Prototype note</div>
            <p className="mt-2 text-[10px] leading-5 text-muted-foreground">MIRROR is showing a frontend preview. The selected behaviors and settings are for demonstration and are not sent to a scanner.</p>
          </div>
        </aside>
      </form>
    </AppShell>
  );
}

function LayersIcon() {
  return <span className="font-mono text-xs font-semibold">M</span>;
}

function DeviceOption({ title, description, icon, selected, onClick }: { title: string; description: string; icon: React.ReactNode; selected: boolean; onClick: () => void }) {
  return <button type="button" aria-pressed={selected} onClick={onClick} className={`flex items-center gap-3 rounded-lg border p-3.5 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}><span className={`flex size-9 items-center justify-center rounded-lg ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>{icon}</span><span className="flex-1"><span className="block text-xs font-medium">{title}</span><span className="mt-1 block text-[10px] text-muted-foreground">{description}</span></span>{selected && <Check className="size-4 text-primary" />}</button>;
}

function SummaryLine({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return <div className="grid grid-cols-[16px_62px_minmax(0,1fr)] items-center gap-2"><span className="text-muted-foreground">{icon}</span><span className="text-muted-foreground">{label}</span><span className="truncate text-right font-medium">{value}</span></div>;
}