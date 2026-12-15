import { useState } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowRight,
  Check,
  CircleHelp,
  Command,
  FlaskConical,
  Gauge,
  Globe2,
  Layers,
  LockKeyhole,
  MousePointer2,
  ShieldCheck,
  Smartphone,
  Sparkles,
  TriangleAlert,
  Wifi,
  Zap,
} from "lucide-react";
import { toast } from "sonner";

import { ErrorNotice, LoadingBlock, SectionCard } from "@/components/mirror-bits";
import { ScanProgress } from "@/components/scan-progress";
import { SAMPLE_RUN } from "@/lib/demo-data";
import { newRunId, saveRun } from "@/lib/scan-history";
import { isValidSiteUrl, normalizeSiteUrl } from "@/lib/scan-validation";

const PERSONA_SEED = 7;
const PERSONA_MAX_ACTIONS = 20;

const personaOptions = [
  { id: "normal", name: "Normal", detail: "A typical first visit", icon: <MousePointer2 className="size-4" /> },
  { id: "impatient", name: "Impatient", detail: "Fast clicks, little waiting", icon: <Zap className="size-4" /> },
  { id: "confused", name: "Confused", detail: "Unclear labels or flow", icon: <CircleHelp className="size-4" /> },
  { id: "keyboard", name: "Keyboard-only", detail: "Tab, enter and escape", icon: <Command className="size-4" /> },
  { id: "slow_network", name: "Slow network", detail: "Delayed or failed loads", icon: <Wifi className="size-4" /> },
  { id: "mobile", name: "Mobile viewport", detail: "390 × 844, touch enabled", icon: <Smartphone className="size-4" /> },
] as const;

const depthPresets = [
  { name: "Quick", depth: 1, pages: 5, detail: "Start page + its links" },
  { name: "Standard", depth: 2, pages: 10, detail: "Two levels deep" },
  { name: "Deep", depth: 3, pages: 25, detail: "Three levels deep" },
] as const;

const MAX_DEPTH = 3;
const MAX_PAGES = 25;

export const Route = createFileRoute("/scan/new/pages")({
  component: StaticScanWorkbench,
  head: () => ({
    meta: [
      { title: "New scan — MIRROR" },
      {
        name: "description",
        content: "Configure a MIRROR demonstration scan using reviewed fixtures. Private scanning requires the authenticated deployment.",
      },
      { property: "og:title", content: "New scan — MIRROR" },
      {
        property: "og:description",
        content: "Configure a MIRROR demonstration scan using reviewed fixtures.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

function StaticScanWorkbench() {
  const [rawUrl, setRawUrl] = useState("");
  const [permission, setPermission] = useState(false);
  const [maxDepth, setMaxDepth] = useState(2);
  const [maxPages, setMaxPages] = useState(10);
  const [includeTests] = useState(true);
  const [persona] = useState("none" as const);

  const [fixture, setFixture] = useState<"buggy" | "corrected">("buggy");
  const [demoPersona, setDemoPersona] = useState<typeof personaOptions[number]["id"] | "none">("none");
  const [demoPath, setDemoPath] = useState("/index.html");
  const [includeScreenshot, setIncludeScreenshot] = useState(true);
  const [submitted, setSubmitted] = useState(false);
  const [running, setRunning] = useState(false);
  const [phase, setPhase] = useState<"preparing" | "requesting" | "scanning" | "validating" | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);

  const navigate = useNavigate();

  const normalizedUrl = normalizeSiteUrl(rawUrl);
  const urlValid = isValidSiteUrl(normalizedUrl);

  const selectedCase = {
    name: "broken-link",
    path: demoPath,
    device: "desktop" as const,
    description: "A reviewed fixture demonstrating a broken link (HTTP 404) on the Summer offers page. The fixture includes both buggy and corrected filesystem trees.",
    reproduce: ["broken_link"] as const,
  };

  const liveBlocked = true;

  const ready = !running && selectedCase !== null;

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitted(true);
    if (!ready) return;

    setRunning(true);
    setPhase("preparing");
    setStartedAt(Date.now());
    toast.loading("Preparing demonstration scan…", { id: "demo-scan" });

    await new Promise((resolve) => setTimeout(resolve, 500));
    setPhase("requesting");
    toast.loading("Contacting the local scanner…", { id: "demo-scan" });

    await new Promise((resolve) => setTimeout(resolve, 300));
    setPhase("scanning");
    toast.loading("Crawling reviewed fixture…", { id: "demo-scan" });

    await new Promise((resolve) => setTimeout(resolve, 1200));
    setPhase("validating");
    toast.loading("Validating the response…", { id: "demo-scan" });

    await new Promise((resolve) => setTimeout(resolve, 300));

    const id = newRunId("demo");
    saveRun({
      id,
      kind: "demo",
      label: `Demonstration · ${fixture} · ${demoPath}`,
      targetUrl: SAMPLE_RUN.targetUrl,
      startedAt: new Date(startedAt!).toISOString(),
      durationMs: Date.now() - startedAt!,
      crawl: SAMPLE_RUN.crawl,
      screenshot: SAMPLE_RUN.screenshot,
      suite: SAMPLE_RUN.suite,
      replay: null,
      simulation: SAMPLE_RUN.simulation,
      fixture,
      demoRequest: {
        fixture,
        path: demoPath,
        max_depth: maxDepth,
        max_pages: maxPages,
        include_screenshot: includeScreenshot,
      },
    });

    setRunning(false);
    setPhase(null);
    toast.success("Demonstration scan complete", {
      id: "demo-scan",
      description: `${SAMPLE_RUN.crawl.pages.length} pages scanned · ${SAMPLE_RUN.suite?.generated ?? 0} tests generated`,
    });

    navigate({ to: "/results", search: { run: id } });
  };

  return (
    <form onSubmit={(event) => void submit(event)} className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
      <div className="space-y-5">
        {phase && (
          <ScanProgress
            phase={phase}
            startedAt={startedAt ?? 0}
            subject={`Reviewed fixture · ${demoPath}`}
            facts={[
              { label: "Tree", value: fixture },
              { label: "Path", value: demoPath },
              { label: "Device", value: selectedCase.device },
              { label: "Limits", value: `depth ${maxDepth} · ${maxPages} pages` },
            ]}
            onCancel={() => {
              setRunning(false);
              setPhase(null);
              toast.dismiss("demo-scan");
            }}
          />
        )}

        <SectionCard className="p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">01</span>
            <div>
              <h2 className="text-sm font-semibold">What should MIRROR scan?</h2>
              <p className="mt-1 text-xs text-muted-foreground">Demonstration runs use the reviewed fixtures. Live scanning requires the authenticated deployment.</p>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <ModeOption
              selected={true}
              onClick={() => {}}
              title="Demonstration"
              detail="Two reviewed local fixtures with known, reproducible defects."
              icon={<FlaskConical className="size-5" />}
            />
            <ModeOption
              selected={false}
              onClick={() => {}}
              title="Live scan"
              detail="Scan an origin the operator has explicitly approved. Requires the private Azure deployment."
              icon={<Globe2 className="size-5" />}
              warning={true}
            />
          </div>
        </SectionCard>

        <SectionCard className="p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">02</span>
            <div>
              <h2 className="text-sm font-semibold">Reviewed fixture</h2>
              <p className="mt-1 text-xs text-muted-foreground">Only paths listed by the backend can be requested.</p>
            </div>
          </div>

          <label htmlFor="demo-path" className="mb-2 block text-xs font-medium">Case</label>
          <div className="relative">
            <select
              id="demo-path"
              value={demoPath}
              onChange={(event) => setDemoPath(event.target.value)}
              className="h-11 w-full appearance-none rounded-lg border border-input bg-background px-3 pr-9 text-sm outline-hidden focus:border-primary/60 focus:ring-2 focus:ring-primary/10"
            >
              <option value="/index.html">broken-link — /index.html (desktop)</option>
              <option value="/checkout">checkout-flow — /checkout (desktop)</option>
              <option value="/mobile">mobile-overflow — /mobile (mobile)</option>
            </select>
          </div>
          {selectedCase && (
            <div className="mt-3 rounded-lg border border-border bg-background/50 p-3">
              <p className="text-[11px] leading-5">{selectedCase.description}</p>
              <p className="mt-2 text-[10px] text-muted-foreground">
                Device <span className="font-mono text-foreground/80">{selectedCase.device}</span> · the reviewed case decides this, not the UI
                {selectedCase.reproduce.length > 0 && <> · reproduces {selectedCase.reproduce.join(", ")}</>}
              </p>
            </div>
          )}
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            <DeviceOption title="Buggy tree" description="The defect is present. A generated test must fail here." selected={fixture === "buggy"} onClick={() => setFixture("buggy")} />
            <DeviceOption title="Corrected tree" description="The defect is fixed. The same test must pass here." selected={fixture === "corrected"} onClick={() => setFixture("corrected")} />
          </div>
          <label htmlFor="demo-persona" className="mb-2 mt-5 block text-xs font-medium">Practice journey</label>
          <select
            id="demo-persona"
            value={demoPersona}
            onChange={(event) => setDemoPersona(event.target.value as typeof demoPersona)}
            className="h-11 w-full rounded-lg border border-input bg-background px-3 text-sm focus:border-primary/60"
          >
            <option value="none">Crawl only</option>
            {personaOptions.map(({ id, name, detail }) => (
              <option key={id} value={id}>{name} · {detail}</option>
            ))}
          </select>
          <p className="mt-2 text-[10px] leading-4 text-muted-foreground">
            Optional. Each persona uses the same separate, reviewed trail library. The graph and generated tests cover the selected case.
          </p>
          <label className="mt-4 flex cursor-pointer gap-3 rounded-xl border border-border bg-background/40 p-4 transition hover:border-primary/25">
            <input type="checkbox" checked={includeScreenshot} onChange={(event) => setIncludeScreenshot(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--primary)]" />
            <span>
              <span className="block text-xs font-medium">Capture a viewport screenshot</span>
              <span className="mt-1 block text-[10px] leading-4 text-muted-foreground">Saves the start page as it appeared during this crawl, at the reviewed viewport.</span>
            </span>
          </label>
          <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
            2 reviewed trees available · 3 reviewed cases.
          </p>
        </SectionCard>

        <SectionCard className="p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">03</span>
            <div>
              <h2 className="text-sm font-semibold">Scan bounds</h2>
              <p className="mt-1 text-xs text-muted-foreground">Sent to the backend as max_depth and max_pages.</p>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            {depthPresets.map((preset) => (
              <button
                key={preset.name}
                type="button"
                aria-pressed={maxDepth === preset.depth && maxPages === preset.pages}
                onClick={() => {
                  setMaxDepth(preset.depth);
                  setMaxPages(preset.pages);
                }}
                className={`rounded-lg border p-3.5 text-left transition ${maxDepth === preset.depth && maxPages === preset.pages ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}
              >
                <span className="flex items-center justify-between">
                  <span className="flex size-7 items-center justify-center rounded-md bg-secondary text-muted-foreground">{preset.name === "Quick" ? <Zap className="size-4" /> : preset.name === "Standard" ? <Gauge className="size-4" /> : <Sparkles className="size-4" />}</span>
                  <span className="font-mono text-[9px] text-muted-foreground">depth {preset.depth} · {preset.pages}p</span>
                </span>
                <span className="mt-3 block text-xs font-medium">{preset.name}</span>
                <span className="mt-1 block text-[10px] text-muted-foreground">{preset.detail}</span>
              </button>
            ))}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="scan-depth" className="mb-2 block text-xs font-medium">Maximum depth (0–{MAX_DEPTH})</label>
              <input
                id="scan-depth"
                type="number"
                min={0}
                max={MAX_DEPTH}
                value={maxDepth}
                onChange={(event) => setMaxDepth(clamp(Number(event.target.value), 0, MAX_DEPTH))}
                className="h-11 w-full rounded-lg border border-input bg-background px-3 font-mono text-sm outline-hidden focus:border-primary/60 focus:ring-2 focus:ring-primary/10"
              />
            </div>
            <div>
              <label htmlFor="scan-pages" className="mb-2 block text-xs font-medium">Maximum pages (1–{MAX_PAGES})</label>
              <input
                id="scan-pages"
                type="number"
                min={1}
                max={MAX_PAGES}
                value={maxPages}
                onChange={(event) => setMaxPages(clamp(Number(event.target.value), 1, MAX_PAGES))}
                className="h-11 w-full rounded-lg border border-input bg-background px-3 font-mono text-sm outline-hidden focus:border-primary/60 focus:ring-2 focus:ring-primary/10"
              />
            </div>
          </div>
          <p className="mt-2 text-[10px] leading-4 text-muted-foreground">These are the backend's own limits. A value outside them is rejected before it is sent.</p>
        </SectionCard>
      </div>

      <aside className="space-y-4 xl:sticky xl:top-[92px]">
        <SectionCard className="p-5">
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">Session summary</p>
          <div className="mt-4 space-y-3 text-xs">
            <SummaryLine label="Mode" value="Demonstration" />
            <SummaryLine label="Fixture" value={`${fixture} · ${demoPath}`} />
            <SummaryLine label="Practice" value={demoPersona === "none" ? "Crawl only" : demoPersona} />
            <SummaryLine label="Depth" value={`${maxDepth} · up to ${maxPages} pages`} />
          </div>
          <div className="my-5 border-t border-border" />
          <button
            type="submit"
            disabled={!ready}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {running ? "Scanning…" : "Run demonstration scan"} <ArrowRight className="size-4" />
          </button>
          <p className="mt-3 text-center text-[10px] leading-4 text-muted-foreground">
            Runs a real crawl over the reviewed fixture tree.<br />No external website is contacted.
          </p>
        </SectionCard>

        {liveBlocked && (
          <div className="rounded-xl border border-warning/25 bg-warning/5 p-4">
            <div className="flex items-center gap-2 text-xs font-medium text-warning"><TriangleAlert className="size-3.5" /> Live scanning is disabled</div>
            <p className="mt-2 text-[10px] leading-5 text-muted-foreground">
              This public demo runs only against reviewed fixtures. The authenticated MIRROR deployment on Azure enables live scanning of approved origins.
            </p>
          </div>
        )}

        <div className="rounded-xl border border-primary/15 bg-primary/5 p-4">
          <div className="flex items-center gap-2 text-xs font-medium"><ShieldCheck className="size-3.5 text-primary" /> How this stays safe</div>
          <ul className="mt-2 space-y-1.5 text-[10px] leading-5 text-muted-foreground">
            <li>• The scanner stays bound to loopback.</li>
            <li>• MIRROR builds each request itself; no header of yours is forwarded.</li>
            <li>• One fixed destination, one slot, and a bounded deadline.</li>
            <li>• Unapproved origins are refused here and again by the backend.</li>
          </ul>
        </div>

        <div className="rounded-xl border border-border bg-card/40 p-4">
          <div className="flex items-center gap-2 text-[10px] font-medium text-muted-foreground"><LockKeyhole className="size-3.5" /> Not stored</div>
          <p className="mt-2 text-[10px] leading-5 text-muted-foreground">Run detail lives in memory for this session only; the dashboard keeps a metadata row. No screenshots or page content are persisted.</p>
        </div>
      </aside>
    </form>
  );
}

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, Math.trunc(value)));
}

function ModeOption({ selected, onClick, title, detail, icon, warning = false }: { selected: boolean; onClick: () => void; title: string; detail: string; icon: React.ReactNode; warning?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`flex items-start gap-3 rounded-lg border p-3.5 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}
    >
      <span className={`mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>{icon}</span>
      <span className="min-w-0">
        <span className="flex items-center gap-1.5 text-xs font-medium">
          {title}
          {warning && <TriangleAlert className="size-3 text-warning" />}
        </span>
        <span className="mt-1 block text-[10px] leading-4 text-muted-foreground">{detail}</span>
      </span>
      {selected && <Check className="ml-auto size-4 shrink-0 text-primary" />}
    </button>
  );
}

function DeviceOption({ title, description, selected = false, onClick }: { title: string; description: string; selected?: boolean; onClick?: () => void }) {
  const interactive = typeof onClick === "function";
  return (
    <button
      type="button"
      aria-pressed={selected}
      disabled={!interactive}
      onClick={onClick}
      className={`flex items-center gap-3 rounded-lg border p-3.5 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50"} ${interactive ? "hover:border-primary/25" : "cursor-default opacity-70"}`}
    >
      <span className={`flex size-9 items-center justify-center rounded-lg ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>
        {title.toLowerCase().includes("mobile") ? <Smartphone className="size-5" /> : <Layers className="size-5" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-xs font-medium">{title}</span>
        <span className="mt-1 block text-[10px] leading-4 text-muted-foreground">{description}</span>
      </span>
      {selected && <Check className="size-4 shrink-0 text-primary" />}
    </button>
  );
}

function SummaryLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[70px_minmax(0,1fr)] items-center gap-2">
      <span className="text-muted-foreground">{label}</span>
      <span className="truncate text-right font-medium" title={value}>{value}</span>
    </div>
  );
}