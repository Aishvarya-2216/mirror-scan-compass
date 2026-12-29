import { useCallback, useEffect, useRef, useState } from "react";
import { Globe2, ShieldCheck } from "lucide-react";
import * as mirrorApi from "@/lib/mirror-api";
import { addSite, inspectSite, listSites, revokeSite } from "@/lib/mirror-api";
import type {
  ApiResult,
  DynamicChallenge,
  DynamicInspectionInput,
  DynamicWebsite,
  Inspection,
  ManagedSite,
  ScanHistory,
} from "@/lib/mirror-backend";
import { pngDataUrl } from "@/lib/mirror-format";
import { NavGraph } from "./nav-graph";
import { RegressionPanel } from "./regression-panel";
import { CodeBlock, DownloadButton, Pill, SectionCard, VerificationBadge } from "./mirror-bits";

const button =
  "min-h-11 rounded-lg border border-border px-4 text-xs font-medium hover:bg-muted disabled:opacity-50";
const primary =
  "min-h-11 rounded-lg bg-primary px-5 text-xs font-semibold text-primary-foreground disabled:opacity-50";

export function ManagedSites({ onDemo }: { onDemo: () => void }) {
  const hasDynamic = Object.hasOwn(mirrorApi, "fetchDynamicStatus");
  const [workflow, setWorkflow] = useState<"dynamic" | "legacy">(hasDynamic ? "dynamic" : "legacy");
  const [mobile, setMobile] = useState(false);
  const [generate, setGenerate] = useState(false);
  const [report, setReport] = useState<Inspection>();

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-5">
      <SectionCard className="min-w-0 space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold">Live inspection</h2>
          <button type="button" className={button} onClick={onDemo}>
            Back to demonstration
          </button>
        </div>
        {hasDynamic && (
          <div role="group" aria-label="Approval workflow" className="flex flex-wrap gap-2">
            {(["dynamic", "legacy"] as const).map((choice) => (
              <button
                type="button"
                key={choice}
                className={button + " aria-pressed:border-primary"}
                aria-pressed={workflow === choice}
                onClick={() => {
                  if (workflow !== choice) {
                    setReport(undefined);
                    setWorkflow(choice);
                  }
                }}
              >
                {choice === "dynamic" ? "Dynamic registration" : "Legacy approval"}
              </button>
            ))}
          </div>
        )}
        <fieldset className="flex min-w-0 flex-wrap gap-x-5 text-xs">
          <legend className="font-medium">Inspection settings</legend>
          {workflow === "legacy" && (
            <label className="flex min-h-11 items-center gap-2">
              <input
                type="checkbox"
                checked={mobile}
                onChange={(e) => setMobile(e.target.checked)}
              />
              Mobile viewport (390 × 844)
            </label>
          )}
          <label className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={generate}
              onChange={(e) => setGenerate(e.target.checked)}
            />
            Generate supported tests
          </label>
        </fieldset>
      </SectionCard>
      {workflow === "dynamic" ? (
        <DynamicRegistryPanel
          onInspect={setReport}
          generate={generate}
          suggestions={report?.dependency_suggestions}
        />
      ) : (
        <LegacyApprovalPanel onInspect={setReport} mobile={mobile} generate={generate} />
      )}
      {report && (
        <SectionCard className="min-w-0 max-w-full p-4 sm:p-6">
          <InspectionReport key={report.page.url} report={report} />
        </SectionCard>
      )}
    </div>
  );
}

interface InspectionPanelProps {
  onInspect: (report: Inspection | undefined) => void;
  mobile: boolean;
  generate: boolean;
}

function LegacyApprovalPanel({ onInspect, mobile, generate }: InspectionPanelProps) {
  const [sites, setSites] = useState<ManagedSite[]>([]);
  const [origin, setOrigin] = useState("");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Only a user-initiated mutation (add, remove, inspect) blocks the form.
  // The background list refresh must never leave "Add website" disabled.
  const [submitting, setSubmitting] = useState(false);
  const active = useRef<{ controller: AbortController; mutation: boolean } | null>(null);

  const run = useCallback(
    async (
      request: (signal: AbortSignal) => Promise<ApiResult<ManagedSite[] | Inspection>>,
      clearOrigin = false,
      mutation = false,
    ) => {
      const current = active.current;
      if (current) {
        // One user action at a time.  A user action may supersede a stale
        // background read, but a background read never disturbs a user action.
        if (!mutation || current.mutation) return;
        current.controller.abort();
      }
      const controller = new AbortController();
      active.current = { controller, mutation };
      setBusy(true);
      if (mutation) setSubmitting(true);
      setError("");
      onInspect(undefined);
      try {
        const result = await request(controller.signal);
        if (controller.signal.aborted) return;
        if (!result.ok) setError(result.error.message);
        else if (Array.isArray(result.data)) {
          setSites(result.data);
          setSelected("");
          if (clearOrigin) setOrigin("");
        } else onInspect(result.data);
      } catch {
        if (!controller.signal.aborted)
          setError("Could not reach the private gateway. Refresh to try again.");
      } finally {
        if (active.current?.controller === controller) {
          active.current = null;
          setBusy(false);
          setSubmitting(false);
        }
      }
    },
    [onInspect],
  );

  const refresh = useCallback(() => run((signal) => listSites({ signal })), [run]);
  useEffect(() => {
    void refresh();
    return () => {
      active.current?.controller.abort();
      active.current = null;
      // Never leave the panel stuck busy after an aborted or superseded request.
      setBusy(false);
      setSubmitting(false);
    };
  }, [refresh]);

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] items-start gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
      <SectionCard className="min-w-0 space-y-5 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Globe2 className="size-5 text-primary" /> Administrator-approved websites
          </h2>
          <button className={button} disabled={busy} onClick={() => void refresh()}>
            Refresh
          </button>
        </div>
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run((signal) => addSite({ data: { origin: origin.trim() }, signal }), true, true);
          }}
        >
          <label htmlFor="site-origin" className="text-xs font-medium">
            Website origin
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id="site-origin"
              type="url"
              required
              maxLength={260}
              autoComplete="off"
              className="min-h-11 min-w-0 flex-1 rounded-lg border border-border bg-background px-3 text-base"
              placeholder="https://example.com"
              value={origin}
              disabled={submitting}
              onChange={(e) => setOrigin(e.target.value)}
            />
            <button className={primary} disabled={submitting || !origin.trim()}>
              Add website
            </button>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            Enter an HTTPS address without a path. Adding it creates a review request and sends no
            traffic to the site.
          </p>
        </form>
        <fieldset className="min-w-0 space-y-3" disabled={submitting}>
          <legend className="text-xs font-semibold">Select an approved website</legend>
          {!sites.length && !busy && !error && (
            <p className="text-xs text-muted-foreground">No websites registered yet.</p>
          )}
          {sites.map((site) => (
            <div
              key={site.id}
              className="space-y-2 rounded-xl border border-border bg-background/40 p-4"
            >
              <label className="flex min-h-11 items-center gap-3 text-sm font-medium">
                <input
                  type="radio"
                  name="site"
                  disabled={site.status !== "approved"}
                  checked={selected === site.id}
                  onChange={() => {
                    setSelected(site.id);
                    onInspect(undefined);
                  }}
                />
                <span className="break-all">{site.origin}</span>
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <Pill
                  className={site.status === "approved" ? "text-success" : "text-muted-foreground"}
                >
                  {site.status}
                </Pill>
                {site.expires_at && (
                  <span className="text-xs">
                    Expiry {new Date(site.expires_at).toLocaleString()}
                  </span>
                )}
                <button
                  className={button + " ml-auto"}
                  onClick={() =>
                    void run((signal) => revokeSite({ data: { id: site.id }, signal }), false, true)
                  }
                >
                  {site.status === "approved" ? "Revoke approval" : "Remove"}
                </button>
              </div>
              <p className="text-xs text-muted-foreground">
                Review ID <code className="select-all break-all">{site.id}</code>
              </p>
            </div>
          ))}
        </fieldset>
        {busy && (
          <p role="status" className="text-sm">
            Waiting for the private scanner…
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
      </SectionCard>
      <SectionCard className="space-y-4 p-5 text-xs leading-5">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="size-5 text-primary" /> Passive inspection
        </h3>
        <p>
          Send the review ID and proof of permission to your administrator. Refresh after approval.
          A disabled site still needs network clearance.
        </p>
        <p className="text-muted-foreground">
          One homepage with its permitted resources. No clicks, form submissions or saved report
          history.
        </p>
        <button
          className={primary + " w-full"}
          disabled={submitting || !selected}
          onClick={() =>
            void run(
              (signal) =>
                inspectSite({ data: { id: selected, mobile, generate_tests: generate }, signal }),
              false,
              true,
            )
          }
        >
          Inspect homepage
        </button>
        {busy && (
          <button
            className={button + " w-full"}
            onClick={() => {
              active.current?.controller.abort();
              active.current = null;
              setBusy(false);
              setSubmitting(false);
              setError("Stopped waiting. The scanner enforces a separate deadline.");
            }}
          >
            Cancel request
          </button>
        )}
      </SectionCard>
    </div>
  );
}

function DynamicRegistryPanel({
  onInspect,
  generate,
  suggestions,
}: Omit<InspectionPanelProps, "mobile"> & { suggestions?: Inspection["dependency_suggestions"] }) {
  const [websites, setWebsites] = useState<DynamicWebsite[]>([]);
  const [urlInput, setUrlInput] = useState("");
  const [mode, setMode] = useState<"public_passive" | "verified_owner">("public_passive");
  const [method, setMethod] = useState<"dns_txt" | "well_known">("dns_txt");
  const [challenge, setChallenge] = useState<DynamicChallenge | null>(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [inspecting, setInspecting] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [changingPause, setChangingPause] = useState(false);
  const [permission, setPermission] = useState(false);
  const [dependencyText, setDependencyText] = useState("");
  const [renderWait, setRenderWait] = useState(4500);
  const [maxPages, setMaxPages] = useState(3);
  const [maxDepth, setMaxDepth] = useState(1);
  const [staging, setStaging] = useState(false);
  const [browserMode, setBrowserMode] = useState<NonNullable<DynamicInspectionInput["browser_mode"]>>("passive");
  const [browserSessionConfirmed, setBrowserSessionConfirmed] = useState(false);
  const [continuationPages, setContinuationPages] = useState(0);
  const [viewport, setViewport] = useState<"desktop" | "tablet" | "mobile">("desktop");
  const [checkAccessibility, setCheckAccessibility] = useState(false);
  const [runningSite, setRunningSite] = useState<string | null>(null);
  const [continuation, setContinuation] = useState<DynamicInspectionInput | null>(null);
  const [paused, setPaused] = useState(false);
  const [dependenciesConfirmed, setDependenciesConfirmed] = useState(false);
  const [lastPassive, setLastPassive] = useState<DynamicInspectionInput | null>(null);
  const [resourceBudget, setResourceBudget] = useState<"adaptive" | "compact" | "extended">(
    "adaptive",
  );
  const [history, setHistory] = useState<ScanHistory>();
  const dependencyOrigins = dependencyText
    .split("\n")
    .map((value) => value.trim())
    .filter(Boolean);
  const invalidDependencies =
    dependencyOrigins.length > 5 ||
    dependencyOrigins.some(
      (value) => !/^https:\/\/[a-z0-9.-]+(?::443)?\/?$/i.test(value) || value.length > 266,
    );
  const [availability, setAvailability] = useState<
    "ready" | "disabled" | "unreachable" | "unknown"
  >("unknown");
  const enabled = availability === "ready";
  const active = useRef<AbortController | null>(null);

  const reload = useCallback(async (signal: AbortSignal) => {
    const [sites, status] = await Promise.all([
      mirrorApi.listDynamicSites({ signal }),
      mirrorApi.fetchDynamicStatus({ signal }),
    ]);
    if (signal.aborted) return;
    if (sites.ok) setWebsites(sites.data);
    else setError(sites.error.message);
    setAvailability(
      status.ok
        ? !status.data.enabled
          ? "disabled"
          : status.data.ready === false
            ? "unreachable"
            : "ready"
        : "unknown",
    );
    if (!status.ok) setError(status.error.message);
  }, []);

  const run = useCallback(async (action: (signal: AbortSignal) => Promise<void>) => {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setStatusMsg("");
    try {
      await action(controller.signal);
    } catch {
      if (!controller.signal.aborted) setError("Could not reach the private scanner.");
    } finally {
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
        setInspecting(false);
      }
    }
  }, []);

  useEffect(() => {
    void run(reload);
    return () => {
      active.current?.abort();
      active.current = null;
    };
  }, [reload, run]);

  useEffect(() => {
    if (!inspecting) return;
    const started = performance.now();
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.floor((performance.now() - started) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [inspecting]);

  async function refreshHistory(signal: AbortSignal) {
    if (!Object.hasOwn(mirrorApi, "listScanHistory")) return;
    const result = await mirrorApi.listScanHistory({ signal });
    if (!signal.aborted) {
      if (result.ok) setHistory(result.data);
      else setError(result.error.message);
    }
  }

  async function inspect(data: DynamicInspectionInput, signal: AbortSignal) {
    setElapsedSeconds(0);
    setInspecting(true);
    setRunningSite(data.id);
    setPaused(false);
    setStaging(false);
    setBrowserSessionConfirmed(false);
    setPermission(false);
    setDependencyText("");
    setDependenciesConfirmed(false);
    if (!data.resume_token) {
      setContinuation(null);
      setLastPassive(null);
      onInspect(undefined);
    }
    const res = await mirrorApi.inspectDynamicSite({ data, signal });
    if (signal.aborted) return;
    if (res.ok) {
      onInspect(res.data);
      if (!data.staging_confirmed && (!data.browser_mode || data.browser_mode === "passive")) {
        const { resume_token: _token, ...passive } = data;
        setLastPassive(passive);
        // Show prior exact origins for review when a redirect or stylesheet
        // discovers another dependency. Each new scan still needs approval.
        setDependencyText(passive.dependency_origins?.join("\n") ?? "");
      }
      setContinuation(
        res.data.resume_token ? { ...data, resume_token: res.data.resume_token } : null,
      );
      setStatusMsg(
        res.data.resume_token
          ? "Partial coverage. You can resume inspection."
          : res.data.coverage?.complete === false
            ? "Inspection finished with partial coverage. Review the limitations below."
            : "Inspection finished. View coverage and evidence below.",
      );
      if (history !== undefined) await refreshHistory(signal);
    } else setError(res.error.message);
  }

  function inspectWebsite(website: DynamicWebsite, signal: AbortSignal, quick = false) {
    const selectedMode = quick ? "passive" : browserMode;
    return inspect(
      {
        id: website.id,
        mobile: viewport === "mobile",
        generate_tests: selectedMode === "passive" && generate,
        permission_confirmed: permission,
        ...(selectedMode !== "passive" ? { browser_mode: selectedMode, browser_session_confirmed: browserSessionConfirmed } : {}),
        ...(!quick && continuationPages ? { continuation_pages: continuationPages } : {}),
        ...(renderWait !== 4500 ? { render_wait_ms: renderWait } : {}),
        ...(viewport === "tablet" ? { device: "tablet" as const } : {}),
        ...(checkAccessibility ? { check_accessibility: true } : {}),
        ...(maxPages !== 3 ? { max_pages: maxPages } : {}),
        ...(maxDepth !== 1 ? { max_depth: maxDepth } : {}),
        ...(resourceBudget === "compact"
          ? { request_limit: 40, response_byte_limit: 8 * 1024 * 1024 }
          : {}),
        ...(resourceBudget === "extended"
          ? { request_limit: 120, response_byte_limit: 24 * 1024 * 1024 }
          : {}),
        ...(!quick && selectedMode === "passive" && staging && website.verification_status === "verified"
          ? { staging_confirmed: true }
          : {}),
        ...(!quick && dependencyOrigins.length > 0
          ? { dependency_origins: dependencyOrigins, dependencies_confirmed: dependenciesConfirmed }
          : {}),
      },
      signal,
    );
  }

  function handleRegister(quick = false) {
    if (quick && (!enabled || !permission || mode !== "public_passive")) return;
    void run(async (signal) => {
      const res = await mirrorApi.registerDynamicSite({
        data: { url: urlInput.trim(), requested_mode: mode },
        signal,
      });
      if (signal.aborted) return;
      if (!res.ok) {
        setError(res.error.message);
        return;
      }
      setUrlInput("");
      setStatusMsg(`Registered ${res.data.canonical_url}.`);
      if (quick) await inspectWebsite(res.data, signal, true);
      if (!signal.aborted) await reload(signal);
    });
  }

  return (
    <SectionCard className="min-w-0 space-y-4 p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="size-4 text-primary" /> Dynamic registration & ownership
          verification
        </h3>
        <button type="button" className={button} disabled={busy} onClick={() => void run(reload)}>
          Refresh registry
        </button>
      </div>
      <p className="text-xs text-muted-foreground">
        {
          {
            ready:
              "The private scanner is accepting registered scans. Site reachability is checked during each scan.",
            disabled: "Private live inspection is disabled on this deployment.",
            unreachable:
              "Private live inspection is unavailable. The egress proxy did not respond.",
            unknown: "Private live inspection availability is unknown.",
          }[availability]
        }
      </p>
      {enabled && (
        <label className="flex min-h-11 flex-wrap items-center gap-2 text-xs">
          Resource budget
          <select
            className="min-h-11 max-w-full rounded-lg border border-border bg-background px-2"
            value={resourceBudget}
            onChange={(event) => {
              const value = event.target.value;
              if (value === "adaptive" || value === "compact" || value === "extended")
                setResourceBudget(value);
            }}
            disabled={busy}
          >
            <option value="adaptive">Adaptive by page limit</option>
            <option value="compact">40 requests and 8 MiB</option>
            <option value="extended">120 requests and 24 MiB</option>
          </select>
        </label>
      )}
      {enabled && (
        <label className="flex min-h-11 items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={permission}
            disabled={busy}
            onChange={(event) => setPermission(event.target.checked)}
          />
          I have permission to inspect this website and the same-origin routes within the selected
          crawl limits.
        </label>
      )}
      <form
        className="flex flex-col gap-2 sm:flex-row"
        onSubmit={(event) => {
          event.preventDefault();
          handleRegister();
        }}
      >
        <input
          aria-label="Dynamic website URL"
          type="url"
          placeholder="https://example.com"
          className="min-h-11 min-w-0 flex-1 rounded-lg border border-border bg-background px-3 text-sm"
          value={urlInput}
          disabled={busy}
          onChange={(e) => setUrlInput(e.target.value)}
        />
        <select
          aria-label="Inspection mode"
          className="min-h-11 rounded-lg border border-border bg-background px-3 text-xs"
          value={mode}
          disabled={busy}
          onChange={(e) => setMode(e.target.value as "public_passive" | "verified_owner")}
        >
          <option value="public_passive">Public passive</option>
          <option value="verified_owner">Verified owner (HTTPS)</option>
        </select>
        <button type="submit" className={primary} disabled={busy || !urlInput.trim()}>
          Register URL
        </button>
        {enabled && mode === "public_passive" && (
          <button
            type="button"
            className={button}
            onClick={(event) => {
              if (event.currentTarget.form?.reportValidity()) handleRegister(true);
            }}
            disabled={busy || !urlInput.trim() || !permission}
          >
            Register and inspect
          </button>
        )}
      </form>
      <label className="flex min-h-11 flex-wrap items-center gap-2 text-xs">
        Ownership verification method
        <select
          className="min-h-11 rounded-lg border border-border bg-background px-3"
          value={method}
          disabled={busy}
          onChange={(event) => setMethod(event.target.value as "dns_txt" | "well_known")}
        >
          <option value="dns_txt">DNS TXT record</option>
          <option value="well_known">HTTPS verification file</option>
        </select>
      </label>
      {enabled && (
        <label className="flex min-h-11 flex-wrap items-center gap-2 text-xs">
          Maximum render wait
          <select
            className="min-h-11 rounded-lg border border-border bg-background px-3"
            value={renderWait}
            disabled={busy}
            onChange={(event) => setRenderWait(Number(event.target.value))}
          >
            <option value={4500}>4.5 seconds</option>
            <option value={10000}>10 seconds</option>
            <option value={20000}>20 seconds</option>
            <option value={30000}>30 seconds</option>
          </select>
        </label>
      )}
      {enabled && (
        <div className="flex flex-wrap gap-x-5 text-xs">
          <label className="flex min-h-11 items-center gap-2">
            Viewport
            <select
              value={viewport}
              onChange={(event) => setViewport(event.target.value as typeof viewport)}
              disabled={busy}
              className="min-h-11 rounded-lg border border-border bg-background px-2"
            >
              <option value="desktop">Desktop (1440 × 900)</option>
              <option value="tablet">Tablet (820 × 1180)</option>
              <option value="mobile">Mobile (390 × 844)</option>
            </select>
          </label>
          <label className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={checkAccessibility}
              disabled={busy}
              onChange={(event) => setCheckAccessibility(event.target.checked)}
            />
            Run axe-core accessibility checks
          </label>
        </div>
      )}
      {enabled && (
        <details className="min-w-0 space-y-3 rounded-lg border border-border p-3">
          <summary className="cursor-pointer text-sm font-medium">Approved dependencies</summary>
          <p id="dependency-help" className="text-xs text-muted-foreground">
            Optional. Enter up to five exact HTTPS origins, one per line, for this inspection only.
            Approved origins may serve public scripts, stylesheets, fonts and images.
          </p>
          <label className="block text-xs">
            Dependency origins
            <textarea
              aria-describedby="dependency-help"
              aria-invalid={invalidDependencies}
              className="mt-1 block min-h-20 w-full max-w-full rounded-lg border border-border bg-background p-2 font-mono text-base"
              placeholder="https://assets.example.com"
              value={dependencyText}
              maxLength={1340}
              disabled={busy}
              onChange={(event) => {
                setDependencyText(event.target.value);
                setDependenciesConfirmed(false);
              }}
            />
          </label>
          {Boolean(suggestions?.length) && (
            <div className="space-y-2">
              <p className="text-xs">Origins observed in the last inspection</p>
              <ul className="space-y-2">
                {suggestions?.map(({ origin, resource_types }) => (
                  <li
                    key={origin}
                    className="flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]"
                  >
                    <span className="text-xs">
                      {origin} · {resource_types.join(", ")}
                    </span>
                    <button
                      type="button"
                      className={button}
                      disabled={
                        busy || dependencyOrigins.length >= 5 || dependencyOrigins.includes(origin)
                      }
                      onClick={() => {
                        setDependencyText([...dependencyOrigins, origin].join("\n"));
                        setDependenciesConfirmed(false);
                      }}
                    >
                      Add for review
                    </button>
                  </li>
                ))}
              </ul>
              {lastPassive && dependencyOrigins.length > 0 && (
                <button
                  type="button"
                  className={button}
                  disabled={busy || invalidDependencies}
                  onClick={() =>
                    void run((signal) =>
                      inspect(
                        {
                          ...lastPassive,
                          staging_confirmed: false,
                          dependency_origins: dependencyOrigins,
                          dependencies_confirmed: true,
                        },
                        signal,
                      ),
                    )
                  }
                >
                  Approve selected origins and rescan
                </button>
              )}
            </div>
          )}
          {invalidDependencies && (
            <p role="alert" className="text-xs text-destructive">
              Enter up to five HTTPS origins without paths, credentials, queries or wildcards.
            </p>
          )}
          {dependencyOrigins.length > 0 && (
            <label className="flex min-h-11 items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={dependenciesConfirmed}
                disabled={busy || invalidDependencies}
                onChange={(event) => setDependenciesConfirmed(event.target.checked)}
              />
              I approve these dependency origins for the next inspection.
            </label>
          )}
        </details>
      )}
      {enabled && (
        <details className="space-y-2">
          <summary className="cursor-pointer text-xs font-medium">Scan mode and crawl limits</summary>
          <label className="block text-xs">
            Browser mode{" "}
            <select value={browserMode} disabled={busy} onChange={(event) => {
              const selected = event.target.value;
              if (selected === "passive" || selected === "real_browser" || selected === "authenticated") {
                setBrowserMode(selected);
                setBrowserSessionConfirmed(false);
                setContinuationPages(selected === "passive" ? 0 : 2);
                setStaging(false);
              }
            }}>
              <option value="passive">Passive Scan</option>
              <option value="real_browser">Real Browser Scan</option>
              <option value="authenticated">Authenticated Scan</option>
            </select>
          </label>
          {browserMode !== "passive" && (
            <label className="flex min-h-11 items-center gap-2 text-xs">
              <input type="checkbox" checked={browserSessionConfirmed} disabled={busy}
                onChange={(event) => setBrowserSessionConfirmed(event.target.checked)} />
              {browserMode === "authenticated"
                ? "Authorize the operator-provisioned disposable test session on this verified site"
                : "Authorize first-party session cookies for this scan"}
            </label>
          )}
          <div className="flex flex-wrap gap-3">
            <label className="text-xs">
              Page limit
              <select
                value={maxPages}
                disabled={busy}
                onChange={(event) => setMaxPages(Number(event.target.value))}
              >
                {[1, 2, 3, 4, 5, 6, 7, 8].map((limit) => (
                  <option key={limit}>{limit}</option>
                ))}
              </select>
            </label>
            <label className="text-xs">
              Automatic continuation pages{" "}
              <select value={continuationPages} disabled={busy || staging || maxDepth === 0}
                onChange={(event) => setContinuationPages(Number(event.target.value))}>
                {[0, 1, 2, 3, 4].map((limit) => <option key={limit}>{limit}</option>)}
              </select>
            </label>
            <label className="text-xs">
              Link depth
              <select
                value={maxDepth}
                disabled={busy}
                onChange={(event) => setMaxDepth(Number(event.target.value))}
              >
                {[0, 1, 2, 3].map((limit) => (
                  <option key={limit}>{limit}</option>
                ))}
              </select>
            </label>
          </div>
          {browserMode === "passive" && websites.some((website) => website.verification_status === "verified") && (
            <label className="flex min-h-11 items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={staging}
                disabled={busy}
                onChange={(event) => setStaging(event.target.checked)}
              />
              Run the operator-reviewed staging plan on this verified site
            </label>
          )}
        </details>
      )}
      {statusMsg && (
        <p role="status" className="text-xs text-muted-foreground">
          {statusMsg}
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
      {continuation && (
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <button
            type="button"
            className={button}
            disabled={busy || !permission}
            onClick={() =>
              void run((signal) =>
                inspect(
                  {
                    ...continuation,
                    max_pages: maxPages,
                    max_depth: maxDepth,
                    permission_confirmed: permission,
                  },
                  signal,
                ),
              )
            }
          >
            Resume passive inspection
          </button>
          <p>
            Confirm permission again to continue with the same viewport and dependency approvals.
            {continuation.dependency_origins?.length
              ? ` Approved origins: ${continuation.dependency_origins.join(", ")}.`
              : ""}
          </p>
        </div>
      )}
      {inspecting && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className="text-xs">
            {paused
              ? "Pause requested. The current page or action may finish first."
              : "Inspecting the live site. Waiting for browser evidence…"}
          </p>
          <span className="text-xs text-muted-foreground tabular-nums">
            Elapsed {elapsedSeconds}s
          </span>
          {runningSite && Object.hasOwn(mirrorApi, "controlInspection") && (
            <button
              type="button"
              className={button}
              disabled={changingPause}
              onClick={async () => {
                const signal = active.current?.signal;
                if (!signal || signal.aborted) return;
                setChangingPause(true);
                try {
                  const result = await mirrorApi.controlInspection({
                    data: { id: runningSite, paused: !paused },
                    signal,
                  });
                  if (signal.aborted || active.current?.signal !== signal) return;
                  if (result.ok) setPaused(result.data.paused);
                  else setError(result.error.message);
                } catch {
                  if (!signal.aborted && active.current?.signal === signal) {
                    setError("Could not update the inspection pause state.");
                  }
                } finally {
                  setChangingPause(false);
                }
              }}
            >
              {paused ? "Resume inspection" : "Pause inspection"}
            </button>
          )}
          <button
            type="button"
            className={button}
            onClick={() => {
              active.current?.abort();
              active.current = null;
              setInspecting(false);
              setBusy(false);
              setStatusMsg("Stopped waiting for the inspection.");
            }}
          >
            Cancel inspection
          </button>
        </div>
      )}
      {challenge && (
        <div className="rounded-lg border border-border bg-background p-3 text-xs space-y-1">
          <p className="font-semibold">Ownership challenge ({challenge.method})</p>
          <p className="font-mono text-[11px] [overflow-wrap:anywhere]">
            {challenge.method === "dns_txt"
              ? `TXT ${challenge.dns_name} = ${challenge.expected_record}`
              : `GET ${challenge.well_known_url} -> ${challenge.expected_record}`}
          </p>
        </div>
      )}
      {Object.hasOwn(mirrorApi, "listScanHistory") && (
        <details
          className="space-y-2 rounded-lg border border-border p-3"
          onToggle={(event) => {
            if (event.currentTarget.open && history === undefined) void run(refreshHistory);
          }}
        >
          <summary className="cursor-pointer text-sm font-medium">Scan history</summary>
          {history?.length === 0 && (
            <p className="text-xs">No completed scans saved in the last 30 days.</p>
          )}
          {history && history.length > 0 && (
            <ol className="max-h-64 space-y-2 overflow-y-auto text-xs">
              {history.map((entry) => (
                <li key={entry.id} className="[overflow-wrap:anywhere]">
                  <time dateTime={entry.completed_at}>
                    {new Date(entry.completed_at).toLocaleString()}
                  </time>
                  {" · "}
                  {entry.origin} · {entry.device} · {entry.rendering} · {entry.pages} visited ·{" "}
                  {entry.findings} findings
                </li>
              ))}
            </ol>
          )}
        </details>
      )}
      {websites.length > 0 && (
        <ul className="space-y-2 text-xs">
          {websites.map((w) => (
            <li
              key={w.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"
            >
              <div className="min-w-0">
                <span className="font-mono [overflow-wrap:anywhere]">{w.canonical_url}</span>
                <span className="ml-2 text-muted-foreground">
                  {w.permitted_mode} · {w.verification_status}
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {w.verification_status !== "verified" && w.verification_status !== "revoked" && (
                  <>
                    <button
                      type="button"
                      className={button}
                      disabled={busy}
                      onClick={() =>
                        void run(async (signal) => {
                          const res = await mirrorApi.startDynamicVerification({
                            data: { id: w.id, method },
                            signal,
                          });
                          if (signal.aborted) return;
                          if (res.ok) {
                            setChallenge(res.data);
                            await reload(signal);
                          } else setError(res.error.message);
                        })
                      }
                    >
                      Start ownership challenge
                    </button>
                    <button
                      type="button"
                      className={button}
                      disabled={busy || w.verification_status !== "pending"}
                      onClick={() =>
                        void run(async (signal) => {
                          const res = await mirrorApi.completeDynamicVerification({
                            data: { id: w.id },
                            signal,
                          });
                          if (signal.aborted) return;
                          if (res.ok) {
                            setStatusMsg(res.data.message);
                            if (res.data.verified) setChallenge(null);
                            await reload(signal);
                          } else setError(res.error.message);
                        })
                      }
                    >
                      Verify now
                    </button>
                  </>
                )}
                {w.verification_status !== "revoked" && (
                  <>
                    <button
                      type="button"
                      className={button}
                      disabled={
                        busy ||
                        !enabled ||
                        invalidDependencies ||
                        (dependencyOrigins.length > 0 && !dependenciesConfirmed) ||
                        w.verification_status === "expired" ||
                        !permission ||
                        (w.verification_status !== "verified" && (staging || browserMode === "authenticated")) ||
                        (browserMode !== "passive" && !browserSessionConfirmed)
                      }
                      onClick={() => void run((signal) => inspectWebsite(w, signal))}
                    >
                      Inspect
                    </button>
                    <button
                      type="button"
                      className={button}
                      disabled={busy}
                      onClick={() =>
                        void run(async (signal) => {
                          const res = await mirrorApi.revokeDynamicSite({
                            data: { id: w.id },
                            signal,
                          });
                          if (signal.aborted) return;
                          if (!res.ok) setError(res.error.message);
                          else {
                            if (challenge?.website_id === w.id) setChallenge(null);
                            if (continuation?.id === w.id) setContinuation(null);
                            setStatusMsg("Registration revoked.");
                            await reload(signal);
                          }
                        })
                      }
                    >
                      Revoke
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

const resourceOutcome = {
  approval_required: "Origin approval required",
  policy_restricted: "Policy restriction",
  scanner_limit: "Scanner resource limit",
  target_defect: "Target resource defect",
  target_access_restricted: "Target access restricted",
  transport_failure: "Transport failure",
  non_passive_method: "Non-passive method blocked",
};

function InspectionReport({ report }: { report: Inspection }) {
  const { page, blocked, findings, limitations } = report;
  const image =
    report.screenshot_media_type === "image/jpeg"
      ? /^[a-z0-9+/]+=*$/i.test(report.screenshot_base64)
        ? `data:image/jpeg;base64,${report.screenshot_base64}`
        : undefined
      : pngDataUrl(report.screenshot_base64);
  const [node, setNode] = useState(page.url);
  const [confirmed, setConfirmed] = useState(false);
  const [severity, setSeverity] = useState("");
  const severities = [...new Set(findings.map((finding) => finding.severity))];
  const { screenshot_base64: _screenshot, resume_token: _resume, routes, ...reportData } = report;
  const safeRoutes = routes?.map(({ screenshot_jpeg: _image, ...route }) => route);
  const filters = findings.filter(
    (finding) =>
      (!confirmed || finding.verification === "confirmed") &&
      (!severity || finding.severity === severity),
  );
  const selected = report.graph.nodes.find((entry) => entry.url === node);
  const scanned = report.graph.nodes.filter((entry) => entry.state === "scanned").length;
  const route = routes?.find((entry) => entry.url === node);
  const routeImage = route?.screenshot_jpeg;
  const accessibility = node === page.url ? report.accessibility : route?.accessibility;
  const observedResourceEvidence =
    (node === page.url ? report.rendering : route?.rendering)?.resource_evidence ?? [];
  const documentErrors = [page, ...(routes ?? []).map((entry) => entry.page)].filter(
    (entry) => entry.status_code >= 400 && ![401, 403, 407, 429].includes(entry.status_code),
  );
  const selectedImage =
    routeImage && /^[a-z0-9+/]+=*$/i.test(routeImage)
      ? `data:image/jpeg;base64,${routeImage}`
      : undefined;
  const reproduction = new Map(report.reproduction?.map((check) => [check.finding_id, check]));
  return (
    <section
      className="min-w-0 max-w-full space-y-3 break-words text-xs leading-5 [overflow-wrap:anywhere]"
      aria-label="Live inspection evidence"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="min-w-0 text-sm font-semibold">{page.title || page.url}</h3>
        <DownloadButton
          filename="mirror-report.json"
          content={JSON.stringify({ ...reportData, routes: safeRoutes }, null, 2)}
          label="Download report JSON"
        />
      </div>
      <p>
        {report.browser_mode === "real_browser" && "Real Browser Scan · "}
        {report.browser_mode === "authenticated" && "Authenticated Scan · "}
        {page.url} · HTTP {page.status_code} ·{" "}
        {report.rendering
          ? report.rendering.load_event_ms === null
            ? "Load event not observed"
            : `Load event at ${report.rendering.load_event_ms} ms`
          : `Load event at ${page.load_duration_ms} ms`}{" "}
        · {report.requests_used} outbound requests · {report.response_bytes} bytes
        {report.request_limit != null && ` · ${report.request_limit} outbound request budget`}
        {report.asset_cache_hits ? ` · ${report.asset_cache_hits} reused public assets` : ""}
      </p>
      {!!report.timings?.length && (
        <details>
          <summary>Scan timing</summary>
          <ul className="space-y-1">
            {report.timings.map((timing, index) => (
              <li key={index}>
                {timing.stage.replaceAll("_", " ")} · {timing.elapsed_ms} ms · {timing.outcome}
              </li>
            ))}
          </ul>
        </details>
      )}
      {report.coverage && (
        <p>
          Coverage · {report.coverage.visited_pages} visited / {report.coverage.discovered_pages}{" "}
          discovered
          {report.coverage.settled_pages !== undefined &&
            ` · ${report.coverage.settled_pages} settled`}
          {report.coverage.complete === true && " · all discovered routes observed and settled"}
          {report.coverage.complete === false && " · partial coverage"}
          {report.coverage.limits.length > 0 &&
            ` · stopped by ${report.coverage.limits.join(", ")}`}
        </p>
      )}
      {documentErrors.length > 0 && (
        <details>
          <summary>Target document errors ({documentErrors.length})</summary>
          <ul>
            {documentErrors.map((entry) => (
              <li key={entry.url}>
                HTTP {entry.status_code} · {entry.url}
              </li>
            ))}
          </ul>
        </details>
      )}
      {report.staging_journey && (
        <details>
          <summary>Reviewed staging journey ({report.staging_journey.steps.length} steps)</summary>
          <ol className="list-decimal pl-5">
            {report.staging_journey.steps.map((step, index) => (
              <li key={index}>
                {step.role} {step.name} · {step.status} · {step.url}
                {Object.entries(step.state).map(
                  ([name, value]) => ` · ${name.replaceAll("_", " ")} ${value}`,
                )}
              </li>
            ))}
          </ol>
          {report.staging_journey.stopped_by && <p>{report.staging_journey.stopped_by}</p>}
        </details>
      )}
      {report.rendering && (
        <div className="space-y-1 rounded-lg border border-border p-3">
          <h4
            className={
              report.rendering.status === "settled" ? "font-semibold" : "font-semibold text-warning"
            }
          >
            {
              {
                settled: "Rendering settled during observation",
                partial: "Rendering may be partial",
                incomplete: "Rendering incomplete at capture",
              }[report.rendering.status]
            }
          </h4>
          {report.rendering.disposition === "authentication_required" && (
            <p>Authentication required</p>
          )}
          {report.rendering.disposition === "policy_restricted" && (
            <p>Policy-restricted rendering</p>
          )}
          {report.rendering.content_visible === false && (
            <p>Visible application content was not verified.</p>
          )}
          <p>
            Observed for {report.rendering.waited_ms} ms
            {report.rendering.timed_out ? " · observation limit reached" : ""}
            {report.rendering.quiet_ms != null
              ? ` · quiet for ${report.rendering.quiet_ms} ms`
              : ""}
          </p>
          {report.rendering.reasons.length > 0 && (
            <ul className="list-disc space-y-1 pl-4">
              {report.rendering.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {report.rendering &&
        (report.rendering.dom_content_loaded_ms != null ||
          report.rendering.first_contentful_paint_ms != null) && (
          <p>
            Browser timing
            {report.rendering.dom_content_loaded_ms != null &&
              ` · DOM ready ${report.rendering.dom_content_loaded_ms} ms`}
            {report.rendering.first_contentful_paint_ms != null &&
              ` · first contentful paint ${report.rendering.first_contentful_paint_ms} ms`}
          </p>
        )}
      {accessibility && (
        <details>
          <summary>
            axe-core · {accessibility.status} · {accessibility.rules_checked} applicable rules
          </summary>
          {accessibility.reason && <p>{accessibility.reason}</p>}
          <ul className="space-y-1">
            {accessibility.violations.map((item) => (
              <li key={item.rule}>
                {item.rule} · {item.impact ?? "impact unavailable"} · {item.elements.join(", ")}
              </li>
            ))}
          </ul>
          {accessibility.manual_review.length > 0 && (
            <p>Manual review · {accessibility.manual_review.join(", ")}</p>
          )}
        </details>
      )}
      {Boolean(report.approved_dependency_origins?.length) && (
        <p>
          Dependency origins approved for this inspection ·{" "}
          {report.approved_dependency_origins?.join(", ")}
        </p>
      )}
      {limitations.map((line) => (
        <p key={line} className="text-warning">
          {line}
        </p>
      ))}
      {report.unsupported_checks?.map((line) => (
        <p key={line} className="text-warning">
          Unsupported check · {line}
        </p>
      ))}
      {report.failed_checks?.map((line) => (
        <p key={line} className="text-warning">
          Failed check · {line}
        </p>
      ))}
      {image && (
        <img
          className="w-full rounded-lg border border-border"
          src={image}
          alt="Entry page at capture"
        />
      )}
      <h4 className="font-semibold">Findings ({findings.length})</h4>
      <label className="flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
        />{" "}
        Confirmed only
      </label>
      {severities.length > 1 && (
        <label className="flex min-h-11 flex-wrap items-center gap-2">
          Severity
          <select
            value={severity}
            onChange={(event) => setSeverity(event.target.value)}
            className="min-h-11 rounded-lg border border-border bg-background px-2"
          >
            <option value="">All severities</option>
            {severities.map((level) => (
              <option key={level}>{level}</option>
            ))}
          </select>
        </label>
      )}
      {findings.length > 0 && filters.length === 0 && (
        <p>No findings match the selected filters.</p>
      )}
      {filters.map((f) => (
        <p key={f.fingerprint}>
          <VerificationBadge verification={f.verification} /> {f.title} · {f.description}
          <span className="block font-mono [overflow-wrap:anywhere]">{f.url}</span>
          {reproduction.get(f.fingerprint) && (
            <span className="block text-muted-foreground">
              {reproduction.get(f.fingerprint)?.reason}
            </span>
          )}
        </p>
      ))}
      <p>
        {report.device ?? (report.mobile ? "Mobile" : "Desktop")} · {scanned}{" "}
        {scanned === 1 ? "page" : "pages"} observed · Sensitive query values are redacted.
      </p>
      <NavGraph graph={report.graph} onSelect={setNode} selectedUrl={node} />
      <p>
        {node} · {selected?.state ?? "discovered"}
        {selected?.status_code ? ` · HTTP ${selected.status_code}` : ""}
      </p>
      {route && (
        <div className="space-y-2 rounded-lg border border-border p-3">
          <h4 className="font-semibold">{route.page.title || route.url}</h4>
          {route.rendering && (
            <p>
              Rendering {route.rendering.status} · {route.rendering.waited_ms} ms
              {route.rendering.disposition === "authentication_required" &&
                " · Authentication required"}
              {route.rendering.disposition === "policy_restricted" && " · Policy restricted"}
              {route.rendering.content_visible === false &&
                " · Visible application content was not verified"}
              {route.rendering.reasons.length > 0 && ` · ${route.rendering.reasons.join(" ")}`}
            </p>
          )}
          {selectedImage && (
            <img
              className="h-auto max-w-full rounded-lg"
              src={selectedImage}
              alt={`Captured viewport of ${route.page.title || route.url}`}
            />
          )}
          <p>
            Passive route visit ·{" "}
            {route.url.includes("#") ? "Client-side fragment" : "Direct document navigation"}
            {route.requests !== undefined && ` · ${route.requests} requests`}
            {route.response_bytes !== undefined && ` · ${route.response_bytes} bytes`}
            {" · "}
            {route.page.failed_requests.length} failed or blocked requests
          </p>
          {route.page.failed_requests.map((request, index) => (
            <p key={index}>
              {request.method} {request.url} · {request.error}
            </p>
          ))}
        </div>
      )}
      {observedResourceEvidence.length > 0 && (
        <details>
          <summary>Selected route resource evidence ({observedResourceEvidence.length})</summary>
          <ul className="space-y-1">
            {observedResourceEvidence.map((issue, index) => (
              <li key={index}>
                {resourceOutcome[issue.kind]} · {issue.method} {issue.url} · {issue.reason}
                {issue.count > 1 && ` · ${issue.count} attempts`}
              </li>
            ))}
          </ul>
        </details>
      )}
      {report.suite && (
        <>
          <p>
            Structured tests cover supported findings across the inspected routes.{" "}
            {Math.max(0, findings.length - report.suite.generated)} findings excluded.
          </p>
          <DownloadButton
            filename="mirror-regression.json"
            content={JSON.stringify(report.suite, null, 2)}
            label="Download regression JSON"
          />
          <RegressionPanel suite={report.suite} bugs={findings} />
        </>
      )}
      {report.portable_specs && report.portable_specs.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="font-semibold">
              Portable Playwright specs ({report.portable_specs.length})
            </h4>
            <DownloadButton
              filename="mirror-portable.spec.ts"
              content={report.combined_portable_spec ?? report.portable_specs.join("\n")}
              label="Download portable .spec.ts"
            />
          </div>
          {report.portable_specs.map((specCode, idx) => (
            <CodeBlock
              key={idx}
              filename={`portable-finding-${idx + 1}.spec.ts`}
              code={specCode}
              meta="MIRROR_BASE_URL"
            />
          ))}
        </div>
      )}
      <details>
        <summary>JavaScript exceptions ({page.javascript_errors.length})</summary>
        {page.javascript_errors.map((e, i) => (
          <p key={i}>{e}</p>
        ))}
      </details>
      <details>
        <summary>Blocked by policy ({blocked.length})</summary>
        {blocked.map((line, i) => (
          <p key={i}>{line}</p>
        ))}
      </details>
    </section>
  );
}
