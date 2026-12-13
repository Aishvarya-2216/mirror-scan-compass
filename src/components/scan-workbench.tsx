/**
 * The New Scan workbench (Phase 6, objectives 3 and 4).
 *
 * It is the only place a run is started, and it only offers what the backend
 * genuinely supports:
 *
 *  * **Demonstration** — the reviewed fixture trees. The caller picks which
 *    reviewed case and which tree; the device comes from the reviewed case, so
 *    the UI cannot ask for a mobile measurement of a desktop page.
 *  * **Live scan** — an approved origin only. The crawl endpoint takes a URL,
 *    a permission flag and depth/page bounds; it has no device parameter, so
 *    the UI says so rather than pretending a viewport choice was applied. A
 *    mobile viewport is reachable through the `mobile` persona, which really
 *    does run the browser at 390 × 844.
 *
 * Every request goes through a server function, the elapsed timer is real, and
 * a failure is rendered with the meaning the adapter gave it. Nothing here
 * reports a page count, a percentage or a finding that the backend did not
 * return.
 */

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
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

import { ErrorNotice, LoadingBlock, SectionCard } from "./mirror-bits";
import { ManagedSites } from "./managed-sites";
import { ScanProgress } from "./scan-progress";
import {
  fetchDemoFixtures,
  fetchScannerConfig,
  startDemoPersona,
  startDemoRegression,
  startDemoScan,
  startLiveCrawl,
  startLiveRegression,
  startLiveSimulation,
} from "@/lib/mirror-api";
import { useScanRunner } from "@/lib/mirror-hooks";
import type { ApiError } from "@/lib/mirror-backend";
import type { ScannerConfig } from "@/lib/mirror-backend";
import {
  MAX_DEPTH,
  MAX_PAGES,
  type CrawlResult,
  type DemoFixtureList,
  type DemoScanResult,
  type PersonaName,
  type RegressionSuite,
  type SimulationResult,
} from "@/lib/mirror-contracts";
import { newRunId, saveRun } from "@/lib/scan-history";
import { isValidSiteUrl, normalizeSiteUrl } from "@/lib/scan-validation";

/** The deterministic seed used for persona runs, so a run can be repeated. */
const PERSONA_SEED = 7;
const PERSONA_MAX_ACTIONS = 20;

type Mode = "demo" | "live";

const personaOptions: { id: PersonaName; name: string; detail: string; icon: React.ReactNode }[] = [
  { id: "normal", name: "Normal", detail: "A typical first visit", icon: <MousePointer2 className="size-4" /> },
  { id: "impatient", name: "Impatient", detail: "Fast clicks, little waiting", icon: <Zap className="size-4" /> },
  { id: "confused", name: "Confused", detail: "Unclear labels or flow", icon: <CircleHelp className="size-4" /> },
  { id: "keyboard", name: "Keyboard-only", detail: "Tab, enter and escape", icon: <Command className="size-4" /> },
  { id: "slow_network", name: "Slow network", detail: "Delayed or failed loads", icon: <Wifi className="size-4" /> },
  { id: "mobile", name: "Mobile viewport", detail: "390 × 844, touch enabled", icon: <Smartphone className="size-4" /> },
];

const depthPresets = [
  { name: "Quick", depth: 1, pages: 5, detail: "Start page + its links" },
  { name: "Standard", depth: 2, pages: 10, detail: "Two levels deep" },
  { name: "Deep", depth: 3, pages: MAX_PAGES, detail: "Three levels deep" },
] as const;

export interface ScanWorkbenchProps {
  /** Prefilled from `/scan/new?url=…`. */
  initialUrl?: string | undefined;
  /** Called with the id of a completed run, once it is stored. */
  onCompleted: (runId: string) => void;
}

export function ScanWorkbench({ initialUrl, onCompleted }: ScanWorkbenchProps) {
  const [mode, setMode] = useState<Mode>("demo");
  const [rawUrl, setRawUrl] = useState(initialUrl ?? "");
  const [permission, setPermission] = useState(false);
  const [maxDepth, setMaxDepth] = useState(2);
  const [maxPages, setMaxPages] = useState(10);
  const [includeTests, setIncludeTests] = useState(true);
  const [persona, setPersona] = useState<PersonaName | "none">("none");

  const [fixture, setFixture] = useState<"buggy" | "corrected">("buggy");
  const [demoPersona, setDemoPersona] = useState<PersonaName | "none">("none");
  const [demoPath, setDemoPath] = useState("/index.html");
  const [includeScreenshot, setIncludeScreenshot] = useState(true);

  const [config, setConfig] = useState<ScannerConfig | null>(null);
  const [configError, setConfigError] = useState<ApiError | null>(null);
  const [fixtures, setFixtures] = useState<DemoFixtureList | null>(null);
  const [fixturesError, setFixturesError] = useState<ApiError | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const runner = useScanRunner();
  const normalizedUrl = useMemo(() => normalizeSiteUrl(rawUrl), [rawUrl]);
  const urlValid = isValidSiteUrl(normalizedUrl);
  const approvedOrigin = useMemo(() => {
    if (!config) return null;
    try {
      const parsed = new URL(normalizedUrl);
      const origin = `${parsed.protocol}//${parsed.hostname}${parsed.port ? `:${parsed.port}` : ""}`;
      return config.approvedTargets.includes(origin) ? origin : null;
    } catch {
      return null;
    }
  }, [config, normalizedUrl]);

  useEffect(() => {
    let live = true;
    void fetchScannerConfig()
      .then((result) => {
        if (!live) return;
        if (result.ok) setConfig(result.data);
        else setConfigError(result.error);
      })
      .catch((thrown: unknown) => {
        if (live) setConfigError({ kind: "error", status: 0, message: thrown instanceof Error ? thrown.message : "Scanner configuration unavailable." });
      });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    void fetchDemoFixtures()
      .then((result) => {
        if (!live) return;
        if (result.ok) {
          setFixtures(result.data);
          const preferred = result.data.cases.find((entry) => entry.name === "broken-link") ?? result.data.cases[0];
          if (preferred) setDemoPath(preferred.path);
        } else {
          setFixturesError(result.error);
        }
      })
      .catch((thrown: unknown) => {
        if (live) setFixturesError({ kind: "error", status: 0, message: thrown instanceof Error ? thrown.message : "The reviewed fixture list could not be loaded." });
      });
    return () => {
      live = false;
    };
  }, []);

  const selectedCase = fixtures?.cases.find((entry) => entry.path === demoPath) ?? null;
  const liveBlocked = config !== null && !config.liveEnabled && !config.managed;
  const ready =
    !runner.busy &&
    (mode === "demo" ? selectedCase !== null : urlValid && permission && approvedOrigin !== null);

  const submit = useCallback(
    async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      setSubmitted(true);
      if (!ready) return;
      if (mode === "demo") {
        const started = Date.now();
        const startedAt = new Date(started).toISOString();
        const body = {
          fixture,
          path: demoPath,
          max_depth: maxDepth,
          max_pages: maxPages,
          include_screenshot: includeScreenshot,
        };
        const outcome = await runner.run<{
          scan: DemoScanResult;
          suite: RegressionSuite | null;
          simulation: SimulationResult | null;
          problems: ApiError[];
        }>(
          async (progress, signal) => {
            progress("requesting");
            const pendingScan = startDemoScan({ data: { ...body, include_regression: true }, signal });
            progress("scanning");
            const scan = await pendingScan;
            if (!scan.ok) return scan;
            signal.throwIfAborted();
            const problems: ApiError[] = [];
            let suite = scan.data.suite ?? null;
            // Phase 6 responses did not include a suite.
            if (!suite) {
              const regression = await startDemoRegression({ data: body, signal });
              if (regression.ok) suite = regression.data.suite;
              else problems.push(regression.error);
            }
            signal.throwIfAborted();
            let simulation: SimulationResult | null = null;
            if (demoPersona !== "none") {
              const result = await startDemoPersona({ data: { persona: demoPersona }, signal });
              if (result.ok) simulation = result.data;
              else problems.push(result.error);
            }
            return { ok: true, data: { scan: scan.data, suite, simulation, problems } };
          },
        );
        if (!outcome) return;
        const id = newRunId("demo");
        saveRun({
          id,
          kind: "demo",
          label: `Demonstration · ${fixture} · ${demoPath}`,
          targetUrl: outcome.scan.crawl.start_url,
          startedAt,
          durationMs: Date.now() - started,
          crawl: outcome.scan.crawl,
          screenshot: outcome.scan.screenshot_base64 || null,
          suite: outcome.suite,
          replay: null,
          simulation: outcome.simulation,
          fixture,
          demoRequest: body,
        });
        if (outcome.problems.length) {
          toast.warning("Partial demonstration results", { description: outcome.problems.map((item) => item.message).join(" ") });
        } else {
          toast.success("Demonstration scan complete", {
            description: `${outcome.scan.crawl.pages.length} pages scanned · ${outcome.suite?.generated ?? 0} tests generated`,
          });
        }
        onCompleted(id);
        return;
      }

      if (!approvedOrigin) return;
      const started = Date.now();
      const startedAt = new Date(started).toISOString();
      const target = normalizedUrl;
      const outcome = await runner.run<{
        crawl: CrawlResult;
        suite: RegressionSuite | null;
        suiteError: ApiError | null;
        simulation: SimulationResult | null;
        simulationError: ApiError | null;
      }>(async (progress, signal) => {
        progress("requesting");
        const pendingCrawl = startLiveCrawl({
          signal,
          data: { url: target, permission_confirmed: true, max_depth: maxDepth, max_pages: maxPages, include_regression: includeTests },
        });
        progress("scanning");
        const crawl = await pendingCrawl;
        if (!crawl.ok) return crawl;

        signal.throwIfAborted();
        let suite = crawl.data.suite ?? null;
        let suiteError: ApiError | null = null;
        if (includeTests && !suite) {
          const regression = await startLiveRegression({
            signal,
            data: { url: target, permission_confirmed: true, max_depth: maxDepth, max_pages: maxPages },
          });
          if (regression.ok) suite = regression.data;
          else suiteError = regression.error;
        }

        let simulation: SimulationResult | null = null;
        let simulationError: ApiError | null = null;
        signal.throwIfAborted();
        if (persona !== "none") {
          const run = await startLiveSimulation({
            signal,
            data: { url: target, permission_confirmed: true, persona, seed: PERSONA_SEED, max_actions: PERSONA_MAX_ACTIONS },
          });
          if (run.ok) simulation = run.data;
          else simulationError = run.error;
        }

        return { ok: true, data: { crawl: crawl.data, suite, suiteError, simulation, simulationError } };
      });
      if (!outcome) return;

      const id = newRunId("live");
      saveRun({
        id,
        kind: "live",
        label: `Live · ${new URL(target).host}`,
        targetUrl: target,
        startedAt,
        durationMs: Date.now() - started,
        crawl: outcome.crawl,
        screenshot: null,
        suite: outcome.suite,
        replay: null,
        simulation: outcome.simulation,
        fixture: null,
        demoRequest: null,
      });
      const problems = [outcome.suiteError, outcome.simulationError].filter((entry): entry is ApiError => entry !== null);
      if (problems.length > 0) {
        toast.warning("Scan complete with partial results", { description: problems.map((entry) => entry.message).join(" ") });
      } else {
        toast.success("Scan complete", { description: "Findings are ready to review." });
      }
      onCompleted(id);
    },
    [approvedOrigin, demoPath, demoPersona, ready, fixture, includeScreenshot, includeTests, maxDepth, maxPages, mode, normalizedUrl, onCompleted, persona, runner],
  );

  if (mode === "live" && config?.managed) {
    return <ManagedSites onDemo={() => setMode("demo")} />;
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
      <div className="space-y-5">
        {runner.phase && (
          <ScanProgress
            phase={runner.phase}
            startedAt={runner.startedAt}
            subject={mode === "demo" ? `Reviewed fixture · ${demoPath}` : normalizedUrl}
            facts={
              mode === "demo"
                ? [
                    { label: "Tree", value: fixture },
                    { label: "Path", value: demoPath },
                    { label: "Device", value: selectedCase?.device ?? "desktop" },
                    { label: "Limits", value: `depth ${maxDepth} · ${maxPages} pages` },
                  ]
                : [
                    { label: "Target", value: approvedOrigin ?? normalizedUrl },
                    { label: "Depth", value: String(maxDepth) },
                    { label: "Max pages", value: String(maxPages) },
                    { label: "Persona", value: persona === "none" ? "not requested" : persona },
                  ]
            }
            onCancel={runner.cancel}
          />
        )}

        {runner.error && <ErrorNotice error={runner.error} onRetry={runner.reset} />}
        {runner.cancelled && (
          <div role="status" className="flex items-start gap-2 rounded-xl border border-border bg-card/60 px-4 py-3 text-[11px] leading-5 text-muted-foreground">
            <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warning" />
            The run was cancelled, so no result was stored. The backend still enforces its own deadline and single-slot lock.
          </div>
        )}

        <SectionCard className="p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">01</span>
            <div>
              <h2 className="text-sm font-semibold">What should MIRROR scan?</h2>
              <p className="mt-1 text-xs text-muted-foreground">Demonstration runs use the reviewed fixtures. Live runs only reach an approved target.</p>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <ModeOption
              selected={mode === "demo"}
              onClick={() => setMode("demo")}
              title="Demonstration"
              detail="Two reviewed local fixtures with known, reproducible defects."
              icon={<FlaskConical className="size-5" />}
            />
            <ModeOption
              selected={mode === "live"}
              onClick={() => setMode("live")}
              title="Live scan"
              detail={config?.managed ? "Manage websites and inspect an approved homepage." : liveBlocked ? "No approved target is configured in this environment." : "Scan an origin the operator has explicitly approved."}
              icon={<Globe2 className="size-5" />}
              warning={liveBlocked}
            />
          </div>
        </SectionCard>

        {mode === "live" ? (
          <>
            <SectionCard className="p-5 sm:p-6">
              <div className="mb-5 flex items-center gap-3">
                <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">02</span>
                <div>
                  <h2 className="text-sm font-semibold">Website</h2>
                  <p className="mt-1 text-xs text-muted-foreground">The origin must appear in the backend's approved list.</p>
                </div>
              </div>
              <label htmlFor="scan-url" className="mb-2 block text-xs font-medium">Website URL</label>
              <div className="flex items-center gap-2 rounded-lg border border-input bg-background px-3 focus-within:border-primary/60 focus-within:ring-2 focus-within:ring-primary/10">
                <Globe2 className="size-3.5 shrink-0 text-muted-foreground" />
                <input
                  id="scan-url"
                  type="url"
                  inputMode="url"
                  autoComplete="url"
                  value={rawUrl}
                  onChange={(event) => setRawUrl(event.target.value)}
                  placeholder="https://your-site.test/"
                  className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-hidden placeholder:text-muted-foreground/60"
                />
              </div>
              {config === null && !configError && <p className="mt-2 text-[10px] text-muted-foreground">Reading the scanner configuration…</p>}
              {config && config.approvedTargets.length > 0 && (
                <p className="mt-2 text-[10px] leading-4 text-muted-foreground">
                  Approved targets:{" "}
                  <span className="font-mono text-foreground/80">{config.approvedTargets.join(", ")}</span>
                </p>
              )}
              {submitted && urlValid && !approvedOrigin && (
                <p role="alert" className="mt-2 text-[11px] text-critical">That origin is not approved for live scanning in this environment. Use the demonstration fixtures instead.</p>
              )}
              {submitted && !urlValid && <p role="alert" className="mt-2 text-[11px] text-critical">Enter a valid http or https website address.</p>}

              <label className={`mt-4 flex cursor-pointer gap-3 rounded-xl border p-4 transition ${permission ? "border-success/35 bg-success/5" : "border-border bg-background/40 hover:border-primary/25"}`}>
                <input type="checkbox" checked={permission} onChange={(event) => setPermission(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--primary)]" />
                <span>
                  <span className="block text-xs font-medium">Permission confirmed</span>
                  <span className="mt-1 block text-[10px] leading-4 text-muted-foreground">I own this website or have explicit permission to test it. The backend rejects a request without this flag.</span>
                </span>
              </label>
            </SectionCard>

            <SectionCard className="p-5 sm:p-6">
              <div className="mb-5 flex items-center gap-3">
                <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">03</span>
                <div>
                  <h2 className="text-sm font-semibold">Viewport</h2>
                  <p className="mt-1 text-xs text-muted-foreground">Reported exactly as the backend behaves.</p>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <DeviceOption title="Desktop" description="1440 × 900 — the only viewport the crawl endpoint uses." selected />
                <DeviceOption title="Mobile" description="390 × 844, available through the mobile persona below." />
              </div>
              <p className="mt-3 flex items-start gap-2 rounded-lg border border-warning/20 bg-warning/5 px-3 py-2.5 text-[10px] leading-4 text-muted-foreground">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />
                <span>
                  The crawl endpoint accepts no device parameter, so a live crawl always runs at the desktop viewport and the choice above is not applied. Horizontal-overflow findings therefore only appear when the <span className="font-medium text-foreground">mobile persona</span> is used, or when a reviewed mobile fixture is scanned.
                </span>
              </p>
            </SectionCard>

            <SectionCard className="p-5 sm:p-6">
              <div className="mb-5 flex items-center gap-3">
                <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">04</span>
                <div>
                  <h2 className="text-sm font-semibold">User behaviour</h2>
                  <p className="mt-1 text-xs text-muted-foreground">Optional. Adds one persona simulation over the same target.</p>
                </div>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                <PersonaOption selected={persona === "none"} onClick={() => setPersona("none")} name="None" detail="Crawl only" icon={<Layers className="size-4" />} />
                {personaOptions.map((option) => (
                  <PersonaOption key={option.id} selected={persona === option.id} onClick={() => setPersona(option.id)} name={option.name} detail={option.detail} icon={option.icon} />
                ))}
              </div>
              {persona !== "none" && (
                <p className="mt-3 text-[10px] text-muted-foreground">
                  Seed <span className="font-mono text-foreground/80">{PERSONA_SEED}</span> · up to <span className="font-mono text-foreground/80">{PERSONA_MAX_ACTIONS}</span> actions. The seed is fixed so the same run can be repeated.
                </p>
              )}
            </SectionCard>
          </>
        ) : (
          <SectionCard className="p-5 sm:p-6">
            <div className="mb-5 flex items-center gap-3">
              <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">02</span>
              <div>
                <h2 className="text-sm font-semibold">Reviewed fixture</h2>
                <p className="mt-1 text-xs text-muted-foreground">Only paths listed by the backend can be requested.</p>
              </div>
            </div>

            {fixturesError && <ErrorNotice error={fixturesError} className="mb-4" />}
            {!fixtures && !fixturesError && <LoadingBlock label="Loading the reviewed fixture list…" hint="Asking the local scanner which cases it can reproduce." />}

            {fixtures && (
              <>
                <label htmlFor="demo-path" className="mb-2 block text-xs font-medium">Case</label>
                <div className="relative">
                  <select
                    id="demo-path"
                    value={demoPath}
                    onChange={(event) => setDemoPath(event.target.value)}
                    className="h-11 w-full appearance-none rounded-lg border border-input bg-background px-3 pr-9 text-sm outline-hidden focus:border-primary/60 focus:ring-2 focus:ring-primary/10"
                  >
                    {fixtures.cases.map((entry) => (
                      <option key={entry.path} value={entry.path}>
                        {entry.name} — {entry.path} ({entry.device})
                      </option>
                    ))}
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
                  onChange={(event) => setDemoPersona(event.target.value as PersonaName | "none")}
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
                  {fixtures.fixtures.length} reviewed {fixtures.fixtures.length === 1 ? "tree" : "trees"} available · {fixtures.cases.length} reviewed {fixtures.cases.length === 1 ? "case" : "cases"}.
                </p>
              </>
            )}
          </SectionCard>
        )}

        <SectionCard className="p-5 sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-xs font-medium text-primary">{mode === "live" ? "05" : "03"}</span>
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
            <SummaryLine label="Mode" value={mode === "demo" ? "Demonstration" : "Live scan"} />
            <SummaryLine label={mode === "demo" ? "Fixture" : "Target"} value={mode === "demo" ? `${fixture} · ${demoPath}` : approvedOrigin ?? (rawUrl ? "not approved" : "not set yet")} />
            {mode === "live" && <SummaryLine label="Tests" value={includeTests ? "Crawl + generate tests" : "Crawl only"} />}
            {mode === "demo" && <SummaryLine label="Practice" value={demoPersona} />}
            {mode === "live" && <SummaryLine label="Persona" value={persona === "none" ? "None" : persona} />}
            <SummaryLine label="Depth" value={`${maxDepth} · up to ${maxPages} pages`} />
          </div>
          <div className="my-5 border-t border-border" />
          {mode === "live" && (
            <label className={`mb-3 flex cursor-pointer gap-2.5 rounded-lg border p-3 transition ${includeTests ? "border-primary/35 bg-primary/5" : "border-border bg-background/40"}`}>
              <input type="checkbox" checked={includeTests} onChange={(event) => setIncludeTests(event.target.checked)} className="mt-0.5 size-3.5 shrink-0 accent-[var(--primary)]" />
              <span className="text-[10px] leading-4 text-muted-foreground">Generate regression tests from this crawl.</span>
            </label>
          )}
          <button
            type="submit"
            disabled={!ready}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {runner.busy ? "Scanning…" : mode === "demo" ? "Run demonstration scan" : "Start live scan"} <ArrowRight className="size-4" />
          </button>
          <p className="mt-3 text-center text-[10px] leading-4 text-muted-foreground">
            {mode === "demo" ? <>Runs a real crawl over the reviewed fixture tree.<br />No external website is contacted.</> : <>Sent through a server function to the local scanner.<br />No browser request reaches the backend directly.</>}
          </p>
        </SectionCard>

        {mode === "live" && liveBlocked && (
          <div className="rounded-xl border border-warning/25 bg-warning/5 p-4">
            <div className="flex items-center gap-2 text-xs font-medium text-warning"><AlertTriangle className="size-3.5" /> Live scanning is disabled</div>
            <p className="mt-2 text-[10px] leading-5 text-muted-foreground">
              This environment has no approved target origin, so MIRROR cannot scan the open internet. The reviewed fixtures are still available. An operator enables live testing by setting an approved origin for the scanner.
            </p>
          </div>
        )}
        {configError && <ErrorNotice error={configError} />}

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
          {warning && <AlertTriangle className="size-3 text-warning" />}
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

function PersonaOption({ selected, onClick, name, detail, icon }: { selected: boolean; onClick: () => void; name: string; detail: string; icon: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`flex items-start gap-3 rounded-lg border p-3 text-left transition ${selected ? "border-primary/45 bg-primary/5" : "border-border bg-background/50 hover:border-primary/25"}`}
    >
      <span className={`mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md ${selected ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"}`}>{icon}</span>
      <span className="min-w-0">
        <span className="block text-xs font-medium">{name}</span>
        <span className="mt-1 block text-[10px] leading-4 text-muted-foreground">{detail}</span>
      </span>
      {selected && <Check className="ml-auto size-3.5 shrink-0 text-primary" />}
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
