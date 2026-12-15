import { useCallback, useEffect, useRef, useState } from "react";
import { Globe2, ShieldCheck } from "lucide-react";
import * as mirrorApi from "@/lib/mirror-api";
import { addSite, inspectSite, listSites, revokeSite } from "@/lib/mirror-api";
import type {
  ApiResult,
  DynamicChallenge,
  DynamicWebsite,
  Inspection,
  ManagedSite,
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
  const [sites, setSites] = useState<ManagedSite[]>([]);
  const [origin, setOrigin] = useState("");
  const [selected, setSelected] = useState("");
  // Keep private observations in this view only, out of demo history and storage.
  const [report, setReport] = useState<Inspection>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [generate, setGenerate] = useState(false);
  const active = useRef<AbortController | null>(null);

  const run = useCallback(
    async (
      request: (signal: AbortSignal) => Promise<ApiResult<ManagedSite[] | Inspection>>,
      clearOrigin = false,
    ) => {
      if (active.current) return;
      const controller = new AbortController();
      active.current = controller;
      setBusy(true);
      setError("");
      setReport(undefined);
      try {
        const result = await request(controller.signal);
        if (controller.signal.aborted) return;
        if (!result.ok) setError(result.error.message);
        else if (Array.isArray(result.data)) {
          setSites(result.data);
          setSelected("");
          if (clearOrigin) setOrigin("");
        } else setReport(result.data);
      } catch {
        if (!controller.signal.aborted)
          setError("Could not reach the private gateway. Refresh to try again.");
      } finally {
        if (controller === active.current) {
          active.current = null;
          setBusy(false);
        }
      }
    },
    [],
  );

  const refresh = useCallback(() => run((signal) => listSites({ signal })), [run]);
  useEffect(() => {
    void refresh();
    return () => {
      active.current?.abort();
      active.current = null;
    };
  }, [refresh]);

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
      <SectionCard className="min-w-0 space-y-5 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Globe2 className="size-5 text-primary" /> My websites
          </h2>
          <button className={button} disabled={busy} onClick={() => void refresh()}>
            Refresh
          </button>
        </div>
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run((signal) => addSite({ data: { origin: origin.trim() }, signal }), true);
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
              disabled={busy}
              onChange={(e) => setOrigin(e.target.value)}
            />
            <button className={primary} disabled={busy || !origin.trim()}>
              Add website
            </button>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            Enter an HTTPS address without a path. Adding it creates a review request and sends no
            traffic to the site.
          </p>
        </form>
        <fieldset className="min-w-0 space-y-3" disabled={busy}>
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
                    setReport(undefined);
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
                    void run((signal) => revokeSite({ data: { id: site.id }, signal }))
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
        {report && <InspectionReport report={report} />}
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
        <fieldset className="space-y-2" disabled={busy}>
          <legend className="font-medium">Inspection settings</legend>
          <label className="flex min-h-11 items-center gap-2">
            <input type="checkbox" checked={mobile} onChange={(e) => setMobile(e.target.checked)} />
            Mobile viewport (390 × 844)
          </label>
          <label className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={generate}
              onChange={(e) => setGenerate(e.target.checked)}
            />
            Generate supported tests
          </label>
        </fieldset>
        <button
          className={primary + " w-full"}
          disabled={busy || !selected}
          onClick={() =>
            void run((signal) =>
              inspectSite({ data: { id: selected, mobile, generate_tests: generate }, signal }),
            )
          }
        >
          Inspect homepage
        </button>
        {busy && (
          <button
            className={button + " w-full"}
            onClick={() => {
              active.current?.abort();
              active.current = null;
              setBusy(false);
              setError("Stopped waiting. The scanner enforces a separate deadline.");
            }}
          >
            Cancel request
          </button>
        )}
        <button className={button + " w-full"} onClick={onDemo}>
          Back to demonstration
        </button>
      </SectionCard>
      <DynamicRegistryPanel onInspect={(res) => setReport(res)} />
    </div>
  );
}

function DynamicRegistryPanel({ onInspect }: { onInspect: (report: Inspection) => void }) {
  const [websites, setWebsites] = useState<DynamicWebsite[]>([]);
  const [urlInput, setUrlInput] = useState("");
  const [mode, setMode] = useState<"public_passive" | "verified_owner">("public_passive");
  const [challenge, setChallenge] = useState<DynamicChallenge | null>(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const hasDynamic =
    Object.hasOwn(mirrorApi, "registerDynamicSite") &&
    Object.hasOwn(mirrorApi, "listDynamicSites");

  const reload = useCallback(async () => {
    if (!hasDynamic) return;
    const res = await mirrorApi.listDynamicSites();
    if (res.ok) setWebsites(res.data);
  }, [hasDynamic]);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (!hasDynamic) return null;

  async function handleRegister(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatusMsg("");
    try {
      const res = await mirrorApi.registerDynamicSite({
        data: { url: urlInput.trim(), requested_mode: mode },
      });
      if (!res.ok) {
        setStatusMsg(res.error.message);
      } else {
        setUrlInput("");
        setStatusMsg(`Registered ${res.data.canonical_url} (${res.data.permitted_mode}).`);
        await reload();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard className="xl:col-span-2 min-w-0 space-y-4 p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="size-4 text-primary" /> Dynamic registration & ownership verification
        </h3>
        <button type="button" className={button} disabled={busy} onClick={() => void reload()}>
          Refresh registry
        </button>
      </div>
      <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => void handleRegister(e)}>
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
      </form>
      {statusMsg && <p className="text-xs text-muted-foreground">{statusMsg}</p>}
      {challenge && (
        <div className="rounded-lg border border-border bg-background p-3 text-xs space-y-1">
          <p className="font-semibold">Ownership challenge ({challenge.method})</p>
          <p className="font-mono text-[11px]">
            {challenge.method === "dns_txt"
              ? `TXT ${challenge.dns_name} = ${challenge.expected_record}`
              : `GET ${challenge.well_known_url} -> ${challenge.expected_record}`}
          </p>
        </div>
      )}
      {websites.length > 0 && (
        <ul className="space-y-2 text-xs">
          {websites.map((w) => (
            <li
              key={w.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"
            >
              <div className="min-w-0">
                <span className="font-mono">{w.canonical_url}</span>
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
                      onClick={async () => {
                        const res = await mirrorApi.startDynamicVerification({
                          data: { id: w.id, method: "dns_txt" },
                        });
                        if (res.ok) setChallenge(res.data);
                        else setStatusMsg(res.error.message);
                      }}
                    >
                      Start DNS challenge
                    </button>
                    <button
                      type="button"
                      className={button}
                      disabled={busy}
                      onClick={async () => {
                        const res = await mirrorApi.completeDynamicVerification({
                          data: { id: w.id },
                        });
                        if (res.ok) {
                          setStatusMsg(res.data.message);
                          await reload();
                        } else {
                          setStatusMsg(res.error.message);
                        }
                      }}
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
                      disabled={busy}
                      onClick={async () => {
                        const res = await mirrorApi.inspectDynamicSite({
                          data: { id: w.id, mobile: false, generate_tests: true },
                        });
                        if (res.ok) onInspect(res.data);
                        else setStatusMsg(res.error.message);
                      }}
                    >
                      Inspect
                    </button>
                    <button
                      type="button"
                      className={button}
                      disabled={busy}
                      onClick={async () => {
                        await mirrorApi.revokeDynamicSite({ data: { id: w.id } });
                        await reload();
                      }}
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

function InspectionReport({ report }: { report: Inspection }) {
  const { page, blocked, findings, limitations } = report;
  const image = pngDataUrl(report.screenshot_base64);
  const [node, setNode] = useState(page.url);
  const [confirmed, setConfirmed] = useState(false);
  return (
    <section
      className="space-y-3 break-words border-t border-border pt-5 text-xs leading-5 [overflow-wrap:anywhere]"
      aria-label="Homepage evidence"
    >
      <h3 className="text-sm font-semibold">{page.title || page.url}</h3>
      <p>
        {page.url} · HTTP {page.status_code} · Load event at {page.load_duration_ms} ms · {report.requests_used}{" "}
        requests · {report.response_bytes} bytes
      </p>
      {limitations.map((line) => (
        <p key={line} className="text-warning">
          {line}
        </p>
      ))}
      {image && (
        <img
          className="w-full rounded-lg border border-border"
          src={image}
          alt="Homepage at capture"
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
      {findings
        .filter((f) => !confirmed || f.verification === "confirmed")
        .map((f) => (
          <p key={f.fingerprint}>
            <VerificationBadge verification={f.verification} /> {f.title} · {f.description}
          </p>
        ))}
      <p>
        {report.mobile ? "Mobile" : "Desktop"} · Only the homepage was visited. Other nodes are
        discovered links with query strings removed.
      </p>
      <NavGraph graph={report.graph} onSelect={setNode} selectedUrl={node} />
      <p>
        {node} · {node === page.url ? "Visited" : "Not visited"}
      </p>
      {report.suite && (
        <>
          <p>
            Export supports confirmed homepage HTTP errors and mobile overflow only.{" "}
            {findings.length - report.suite.generated} findings excluded. No automatic replay.
          </p>
          <RegressionPanel suite={report.suite} bugs={findings} />
        </>
      )}
      {report.portable_specs && report.portable_specs.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="font-semibold">Portable Playwright specs ({report.portable_specs.length})</h4>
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
