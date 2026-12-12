# Phase 6 — Frontend/Backend Integration

This document explains the design of the Phase 6 integration: how the React
frontend reaches the local FastAPI scanner, why it does so the way it does, and
which decisions were taken deliberately so the interface cannot present invented
data as a real result.

## 1. The shape of the integration

```
 Browser (React 19 / TanStack Start)
   │  calls a typed server function — never `fetch("http://127.0.0.1:8000")`
   ▼
 src/lib/mirror-api.ts          createServerFn({ strict: false }) — server runtime only
   ▼
 src/lib/mirror-backend.ts      request(): builds headers from nothing, one fixed origin
   ▼
 FastAPI backend on loopback    POST /api/v1/…   (rejects browsers and remote clients)
   ▼
 Playwright Chromium            crawls reviewed fixtures or an approved origin
```

Nothing in the browser ever knows the backend address. `src/lib/mirror-api.ts`
is the only door, and each export there is a server function whose handler lives
in `src/lib/mirror-backend.ts`.

### Endpoints the UI uses

| Server function | Backend route | Notes |
| --- | --- | --- |
| `fetchHealth` | `GET /health` | Drives the workspace status chip. |
| `fetchScannerConfig` | *(none)* | Local computation: whether live scanning is possible, the approved origins and the limits. No probe is sent. |
| `fetchDemoFixtures` | `GET /api/v1/demo/fixtures` | The reviewed cases the demonstration can reproduce. |
| `startDemoScan` | `POST /api/v1/demo/scan` | Crawl one reviewed tree and generate a suite from that same crawl. |
| `startDemoRegression` | `POST /api/v1/demo/regression` | Generate Playwright tests from a reviewed tree. |
| `replayDemoSuite` | `POST /api/v1/demo/replay` | The only route that reports a test as *executed*. |
| `startLiveScan` | `POST /api/v1/scan` | One approved page, one screenshot. |
| `startLiveCrawl` | `POST /api/v1/crawl` | Bounded crawl of an approved origin. |
| `startLiveRegression` | `POST /api/v1/regression` | Crawl an approved origin, then generate tests. |
| `startLiveSimulation` | `POST /api/v1/simulate` | One persona over an approved origin. |

Every response is parsed with the Zod contracts in
`src/lib/mirror-contracts.ts` before any component sees it. The schemas use
`.default()` for additive fields, so a backend that grows a new field is
tolerated; a response that *changes shape* is rejected and surfaces as
`"The scanner returned an unexpected response shape."` rather than reaching the
UI half-parsed.

## 2. Security architecture

The backend is deliberately hostile to being driven from a page:

* it rejects any `POST` carrying an `Origin` header,
* it rejects any request whose TCP client address is not loopback,
* it requires a `Host` header of `127.0.0.1`, `localhost` or `[::1]`.

A browser `fetch` to the loopback address always carries an `Origin` and the
page's own `Host`, so it can never satisfy those rules — and no CORS relaxation
is needed, because the browser never talks to the backend at all.

The adapter (`src/lib/mirror-backend.ts`) therefore guarantees:

* **One fixed destination.** `MIRROR_BACKEND_URL` is resolved once and validated
  as a bare loopback origin. Anything that is not loopback (a LAN address,
  `0.0.0.0`, a public host, a cloud metadata host) fails closed and no request is
  sent. There is no path by which a caller can choose a destination.
* **No forwarded client headers.** The header set is *built from nothing*:
  `{ accept: "application/json" }`, plus `content-type` on a POST. `Host`,
  `Origin`, `Referer`, `Cookie`, `Authorization` and `X-Forwarded-For` are never
  copied from the incoming request. `redirect: "error"` stops a redirect from
  carrying the call off the fixed destination.
* **Approved targets only.** `MIRROR_ALLOWED_ORIGINS` is empty by default. A live
  operation is refused locally — before any fetch — when the target's origin is
  not on that list. The backend refuses it again independently.
* **Bounded work.** A single in-process `OperationRegistry` (shared by every
  server function in the process, so two browser tabs share it) refuses a
  duplicate concurrent operation of the same kind and rate-limits live scans to
  5 per minute, matching the backend's own `SCANS_PER_MINUTE`. A POST body over
  4 KiB is rejected before it is sent. Each call has its own deadline (5 s for
  status, 20 s live, 100 s demonstration, 210 s replay) combined with any caller
  signal without relying on `AbortSignal.any`.
* **No secrets, no addresses.** No API key is used anywhere in this path, and
  `scannerConfig()` reports only *whether* live testing is possible, which
  origins the operator approved, and the numeric limits — never the backend URL.

Failures keep their meaning. The adapter returns an `ApiResult` with a
`kind` of `offline` / `timeout` / `cancelled` / `rejected` / `invalid` / `busy` /
`error`, and each one renders as specific copy (`Scanner offline`, `Scanner
timed out`, `Not permitted`, …) rather than a generic error.

## 3. Demonstration mode vs. live mode

* **Demonstration** scans the reviewed fixture trees served by the backend's own
  loopback fixture server. The caller chooses only *which* reviewed tree
  (`buggy` / `corrected`), *which* reviewed path, and how far — there is no host
  to supply. The crawl findings and generated suite are returned together from
  one backend operation, so they cannot refer to different fixtures. The device
  comes from the reviewed case, so the UI cannot ask for a mobile measurement
  of a desktop page.
* **Live** scans an origin the operator approved. The crawl endpoint takes a URL,
  a permission flag and depth/page bounds; it has **no device parameter**, so the
  UI says the desktop viewport always applies and that a mobile viewport is
  reached through the `mobile` persona instead of pretending a viewport choice
  was applied.

The two paths never cross: a demonstration run calls only the `/demo/*` routes,
and a live run calls only the live routes. When no approved origin is
configured, live scanning is shown as disabled rather than silently failing.

## 4. Session history — the only persistence Phase 6 adds

Design decision, implemented in `src/lib/scan-history.ts`:

* **The full run lives in memory only.** Crawl results, screenshots and generated
  tests are held in a module-level `Map` for the life of the session. Nothing is
  written to disk and nothing is sent anywhere.
* **Only metadata survives a navigation.** A summary row — counts and duration,
  never a screenshot, never page HTML, never console text — is written to
  `sessionStorage`, which the browser discards when the tab closes. That is what
  lets the dashboard show an honest recent-runs list without persisting sensitive
  website content.
* **The store is capped** at 20 summary rows and 12 in-memory runs, so a long
  session cannot grow without bound. `saveRun` is idempotent by id, so replaying a
  suite updates a run instead of duplicating it in the dashboard count.

Because the store is deliberately ephemeral, a hard reload loses the run detail.
The results page says so plainly ("This run is no longer in memory") instead of
falling back to sample data.

## 5. Honesty rules the UI enforces

These are the reasons several components exist in the shape they do:

* **No invented progress.** The backend exposes no job id and reports no
  per-page progress — a crawl is one request that answers when finished.
  `scan-progress.tsx` shows the four real steps of the request, a real elapsed
  timer, the limits the scan will honour, and a cancel control that stops
  *waiting* (it cannot kill a Chromium run already in flight).
* **No unexecuted test claimed as passing.** `regression-panel.tsx` describes a
  test as executed only when a `DemoReplayResult` says so. Without one it prints
  "Not run in this session", including for a test whose code was generated
  successfully.
* **No fabricated statistics.** The dashboard has two explicitly separated
  sources — *This session* (real metadata rows) and *Sample data*
  (`SAMPLE_HISTORY`, labelled, "no scan produced them"). When the session has no
  runs the dashboard shows zero, not sample numbers.
* **Unsupported is stated, not guessed.** A finding the generator cannot turn
  into a reliable assertion is reported as unsupported with the blocking
  condition named, never with an invented selector.
* **Untrusted text is rendered as text.** Scanned content can come from a page
  the tester does not control, so links pass through `safeExternalHref` (rejecting
  `javascript:`, `data:`, `file:` and relatives) and screenshots pass through
  `pngDataUrl` (which requires a PNG signature) before rendering.

## 6. Running it

The backend stays bound to loopback.

```powershell
# Terminal 1 — the scanner
cd backend
python -m pip install -r requirements.txt
python -m playwright install --only-shell chromium
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — the frontend
bun install
bun run dev
```

Environment (server-side only):

* `MIRROR_BACKEND_URL` — the backend origin. Defaults to `http://127.0.0.1:8000`.
  Must be a loopback origin; anything else is rejected.
* `MIRROR_ALLOWED_ORIGINS` — comma-separated origins a live scan may target.
  Empty by default, which disables live scanning and leaves the demonstration
  fixtures available.

In a cloud dev environment, run both processes as above and forward only the
frontend port. The backend port must not be exposed publicly — the integration
is designed on the assumption that it is not.

## 7. Testing

* **Frontend (Vitest + jsdom).** `src/test/` covers the request adapter and its
  security boundary (`mirror-backend.test.ts`), the formatting/honesty helpers
  (`mirror-format.test.ts`), the session store (`scan-history.test.ts`), the
  hooks (`backend-status.test.ts`), the components (`nav-graph.test.tsx`,
  `finding-detail.test.tsx`, `regression-panel.test.tsx`, `mirror-bits.test.tsx`)
  and the routes themselves through a real router (`routes.test.tsx`,
  `scan-workbench.test.tsx`). Run with `npm test`.
* **Backend end-to-end.** `backend/tests/test_demo_scan.py` drives the whole
  Phase 6 contract through the HTTP API — crawl a reviewed tree, detect its real
  defects, generate Playwright tests, then replay them against the buggy and
  corrected trees. It needs Chromium, so it runs in GitHub Actions;
  `.github/workflows/ci.yml` runs it as its own labelled step so the e2e result
  is reported on its own.

The local Windows sandbox cannot launch Chromium (`BrowserType.launch: spawn
UNKNOWN`), so browser-backed verification happens in CI. No test is skipped or
weakened to accommodate that.
