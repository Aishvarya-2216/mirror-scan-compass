import { useCallback, useEffect, useRef, useState } from "react";
import { Globe2, ShieldCheck } from "lucide-react";
import { addSite, inspectSite, listSites, revokeSite } from "@/lib/mirror-api";
import type { ApiResult, Inspection, ManagedSite } from "@/lib/mirror-backend";
import { pngDataUrl } from "@/lib/mirror-format";
import { Pill, SectionCard, VerificationBadge } from "./mirror-bits";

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
  const active = useRef<AbortController | null>(null);

  const run = useCallback(
    async (request: (signal: AbortSignal) => Promise<ApiResult<ManagedSite[] | Inspection>>) => {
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
          setOrigin("");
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
            void run((signal) => addSite({ data: { origin: origin.trim() }, signal }));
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
          One desktop homepage with its permitted resources. No clicks, form submissions or saved
          report history.
        </p>
        <button
          className={primary + " w-full"}
          disabled={busy || !selected}
          onClick={() => void run((signal) => inspectSite({ data: { id: selected }, signal }))}
        >
          Inspect homepage
        </button>
        <button className={button + " w-full"} onClick={onDemo}>
          Back to demonstration
        </button>
      </SectionCard>
    </div>
  );
}

function InspectionReport({ report }: { report: Inspection }) {
  const { page, blocked, findings, limitations } = report;
  const image = pngDataUrl(report.screenshot_base64);
  return (
    <section
      className="space-y-3 break-words border-t border-border pt-5 text-xs leading-5 [overflow-wrap:anywhere]"
      aria-label="Homepage evidence"
    >
      <h3 className="text-sm font-semibold">{page.title || page.url}</h3>
      <p>
        {page.url} · HTTP {page.status_code} · {page.load_duration_ms} ms · {report.requests_used}{" "}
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
      {findings.map((f) => (
        <p key={f.fingerprint}>
          <VerificationBadge verification={f.verification} /> {f.title} · {f.description}
        </p>
      ))}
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
