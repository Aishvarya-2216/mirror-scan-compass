# MIRROR

MIRROR is a local website testing workbench. It helps a developer answer three questions before shipping a change. Which pages did a browser actually reach? What went wrong there? Can a repeatable check distinguish the broken build from the fixed one?

Chromium visits an approved site, records the navigation graph and collects evidence. The workbench separates confirmed observations from suspicions. For supported defects it generates Playwright tests and lets you compare two reviewed local builds. No account, database, external AI service or paid API is required.

Private live inspection uses registered origins, a bounded Chromium session and an optional egress proxy. Live evidence depends on the target's authorization, reachable same-origin assets and the capture window. The [public GitHub Pages demo](https://aishvarya-2216.github.io/mirror-scan-compass/) offers an interactive sample report without private infrastructure.

## Run locally

Use Python 3.12, Node.js 24, Bun 1.4.5 and a Chromium-compatible Linux environment. CI uses Ubuntu 24.04. Start in the repository root. These commands use a POSIX shell.

```sh
bun install --frozen-lockfile --ignore-scripts
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m playwright install --with-deps --only-shell chromium
```

Installing browser system libraries can require administrator privileges. On a machine with those libraries installed, omit `--with-deps`. The built-in demonstration starts its own fixture server. Leave `MIRROR_ALLOWED_ORIGINS` and `MIRROR_FIXTURE_PORT` unset.

Start FastAPI in the first terminal with the virtual environment active.

```sh
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

In a second terminal at the repository root, check the API and start the workbench.

```sh
curl --fail http://127.0.0.1:8000/health
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [New scan](http://127.0.0.1:5173/scan/new). The banner should read **Local scanner online**. If another port is required, set `MIRROR_BACKEND_URL` to the matching bare loopback origin for the frontend server. Never put it in a browser-exposed environment variable.

### Private release

Use the [Azure deployment guide](docs/deployment.md) for authenticated live mode, Tailscale Serve, persistent release settings and the optional proxy. The [production engineering review](docs/production-hardening.md) covers the audit, test scope and live validation gates. The [recovery guide](docs/recovery.md) covers disabling egress and retaining registry data through rollback.

### Cloud development

[Validation and release gates](docs/phase8c.md) separates controlled Linux evidence from unverified live website behavior.

[Private release and phone setup](docs/phase8b.md) covers hosting limits, optional private HTTPS, smoke checks and rollback.

See the [private Linux stack](docs/phase8a.md) for the authenticated Docker gateway, mobile access, and the separate administrator review required before passive website inspection.

Run both services and the browser on the same private development machine. Use the provider's private desktop or a private SSH tunnel to the UI's loopback port. Disable automatic public port forwarding. Never publish the API, fixture server or the UI's server functions. A hosted static frontend alone cannot run this workflow. For environments without an interactive desktop, the CI workflow runs the same local stack headlessly.

## Show the product

1. Choose **Demonstration**, **broken-link**, **Buggy tree** and **Keyboard-only** under **Practice journey**. Leave the screenshot enabled and depth at least one.
2. Run the scan. Follow the graph from `/index.html` to the missing document. Inspect the 404 and reproduction path. Expand **Inspect start page screenshot** to see the link's source page.
3. Read **Persona journey**. It records real steps and checks on the separate reviewed trail library. Try **Mobile viewport** or **Slow network** on another run. The graph and generated suite describe the selected case.
4. Download the generated `.spec.ts`. Choose **Run the replay** to compare the full supported case set across the buggy and corrected trees. A generated test has no execution result until replay runs.
5. Run **Corrected tree** with **Crawl only** to see the clean report. Try **mobile-overflow** to see a real phone-sized capture. The dashboard keeps session metadata. Reloading discards detailed evidence.

The labelled sample preview is illustrative. Use a new demonstration run for measured findings. The [validation report](docs/phase7-validation.md) explains the measurements, missed cases, security review and approval process.

## How the parts fit

```mermaid
flowchart TD
    UI[React 19 / TypeScript / Tailwind] --> Fn[TanStack Start server functions]
    Fn -->|Validated loopback requests| API[FastAPI / Pydantic]
    API --> Gate[Permission, origin, pinned IPv4 and budgets]
    Gate --> Browser[Isolated Playwright Chromium]
    Browser --> BFS[Breadth-first crawl]
    Browser --> Persona[Seeded persona journeys]
    BFS --> Signals[DOM, HTTP, timing and script observations]
    Persona --> Signals
    Signals --> Detect[14 detectors and fingerprint grouping]
    Detect --> Report[Findings and supporting evidence]
    Report --> Export[Structured tests and TypeScript export]
    Export --> Replay[Controlled replay on reviewed fixture pairs]
```

- **Breadth-first search** uses a queue. It visits the start page, then its neighbours, then their neighbours. A visited set prevents duplicate work. Each link stays in the graph even when the destination was seen already. Fragments are ignored for document identity and queries are preserved.
- **Personas** share a bounded session and a deterministic seed. Normal follows approved controls. Impatient repeats safe actions. Confused checks validation. Keyboard checks focus order. Mobile uses touch and a 390 × 844 viewport. Slow network delays delivery. Only the reviewed fixture can receive active persona interactions.
- **Detection** applies rules to measurements such as HTTP status, failed resources, DOM geometry, focus styles and uncaught exceptions. A fingerprint combines category, normalized location and evidence key. The same observed defect can be grouped without losing its context.
- **Regression tests** are structured actions and assertions. A renderer exports TypeScript and a separate interpreter runs approved local comparisons in fresh contexts. Unstable or missing evidence gets an unsupported reason.

## Local API

Use server-side requests with fixed-length JSON bodies. Browser submissions directly to FastAPI are refused. A demo request needs no target URL.

```sh
curl --fail http://127.0.0.1:8000/api/v1/demo/scan \
  -H 'Content-Type: application/json' \
  -d '{"fixture":"buggy","path":"/index.html","max_depth":1,"max_pages":5,"include_regression":true}'
```

| Method and path | Purpose |
| --- | --- |
| GET /health | Check availability |
| GET /api/v1/demo/fixtures | List reviewed paths, devices and trees |
| POST /api/v1/demo/scan | Crawl a reviewed case with optional `include_screenshot` and `include_regression` |
| POST /api/v1/demo/simulate | Supply only `persona`, one of `normal`, `impatient`, `confused`, `keyboard`, `mobile`, `slow_network` |
| POST /api/v1/demo/regression | Generate a standalone suite from a reviewed crawl |
| POST /api/v1/demo/replay | Generate and compare the reviewed case set. Accepts the demo body and uses its page cap |
| POST /api/v1/scan | Observe one approved URL and capture its viewport |
| POST /api/v1/crawl | Traverse approved pages with optional `include_regression` |
| POST /api/v1/simulate | Run a bounded persona, inspection only outside the reviewed fixture |
| POST /api/v1/regression | Generate a suite from a standalone approved crawl |

Live operations require `url` and `permission_confirmed: true` plus independent approval by the server. Crawl bounds are 0–4 levels and 1–20 pages. For response fields, limits and examples see [backend reference](backend/README.md). For local verification, see [test commands](docs/phase7-validation.md#reproduce-the-checks) and [CI](.github/workflows/ci.yml).
