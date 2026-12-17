# MIRROR backend

Start with the [current quickstart](../README.md) for the integrated demo, then
see the [validation report](../docs/phase7-validation.md) for the combined
crawl and test response, practice personas, current limits and audit results.
The standalone examples below use a separate fixture port.

This local FastAPI service uses headless Chromium to test an approved site.
`POST /api/v1/scan` checks one page and returns a screenshot.
`POST /api/v1/crawl` explores internal links and returns a graph and findings.
`POST /api/v1/simulate` runs one user persona and records its actions and evidence.
`POST /api/v1/regression` crawls the site, then turns the detected bugs into
downloadable Playwright regression tests — deterministically, with no AI service.
The React workbench calls this service through TanStack server functions. There is no database, paid service or API key.

## Install

Use an up-to-date Python 3.11 or newer. From the repository root, run these commands
in a POSIX shell.

```sh
cd backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install --only-shell chromium
```

If Linux reports missing browser libraries, Playwright also provides
`python -m playwright install --with-deps --only-shell chromium`. Installing system
libraries may require an administrator.

## Try the included fixture

Keep both services on **127.0.0.1**. Use separate terminals in `backend/` and
activate the virtual environment in each with `. .venv/bin/activate`.
Do not expose the API through a tunnel, reverse proxy or public interface.

**Terminal 1** serves only the controlled files in `fixture/`.

```sh
python -m http.server 8766 --bind 127.0.0.1 --directory fixture
```

**Terminal 2** approves that exact loopback port for this run and starts the API.

```sh
MIRROR_FIXTURE_PORT=8766 python -m uvicorn app.main:app \
  --host 127.0.0.1 --port 8765 --workers 1 --no-proxy-headers
```

**Terminal 3** checks liveness and requests a scan. Set `permission_confirmed`
to `true` only for a site you own or have explicit permission to test.

```sh
curl -fsS http://127.0.0.1:8765/health
curl -fsS http://127.0.0.1:8765/api/v1/scan \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://127.0.0.1:8766/","permission_confirmed":true}' \
  -o scan.json
```

The health endpoint returns `{"status":"ok"}`. It does not launch Chromium.
Decode the screenshot and print the rest of the scan in the same terminal.

```sh
python - <<'PY'
import base64
import json
from pathlib import Path

result = json.loads(Path("scan.json").read_text())
png = base64.b64decode(result.pop("screenshot_base64"), validate=True)
Path("scan.png").write_bytes(png)
print(json.dumps(result, indent=2))
PY
```

The fixture deliberately throws a JavaScript error and requests a missing image.
Look for both in the report, along with the link that `fixture.js` adds.

In **Terminal 3**, try the multi-page fixture too. Keep the trailing slash on
`/crawl/` so the file server serves the index directly. Permission must cover
all the pages the crawler may visit.

```sh
curl -fsS http://127.0.0.1:8765/api/v1/crawl \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://127.0.0.1:8766/crawl/","permission_confirmed":true,"max_depth":3,"max_pages":10}' \
  | python -m json.tool
```

Guide and Help both link to the missing page. Look for both edges in the graph
and a single `broken_link` finding via Guide. The fixture also includes a loop,
duplicate links, a link added by JavaScript, a missing image and script errors.

To test the **persona fixture**, run this in the same terminal. The example
prints the action log and findings without printing the large screenshot strings.

```sh
curl -fsS http://127.0.0.1:8765/api/v1/simulate \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://127.0.0.1:8766/personas/","permission_confirmed":true,"persona":"confused","seed":7,"max_actions":16}' \
  | python -c 'import json, sys
report = json.load(sys.stdin)
print(json.dumps({k: report[k] for k in ("actions", "findings", "limits_reached")}, indent=2))'
```

Look for the empty email that passes validation despite its required label.
Then follow the finding path to the script error on the Help page. Try other
persona names from the table below. All three endpoints share the same rate
limit, so allow a minute between batches of five requests.

The API keeps no history. Treat reports and screenshots as sensitive. Stop both
servers with **Ctrl+C** when done.

## Private dynamic inspections

The authenticated gateway provides the `/api/v1/registry/*` endpoints to the
private workbench. Register a public origin with `POST /api/v1/registry/register`.
Inspect by registration ID using `POST /api/v1/registry/inspect` with
`permission_confirmed: true` for an unverified registration. Use the DNS TXT or
HTTPS file challenge to establish ownership. Verified registrations allow up to
two same-origin linked documents after the entry page. The whole inspection
shares one request budget. Revoking a registration cancels an active inspection
and refuses subsequent requests for that ID.

The status route reports whether the dynamic overlay is enabled and whether
the proxy accepts a connection. A live report carries entry-page evidence,
per-page graph states, and explicit failed or unsupported checks. Dynamic
entry redirects are limited to the pinned same origin.

To allow cross-origin public assets on a single dynamic inspection, pass
`dependency_origins` (up to five exact HTTPS origins) and
`dependencies_confirmed: true` in the inspection request. For example:

```json
{
  "id": "<registration ID>",
  "permission_confirmed": true,
  "dependency_origins": ["https://assets.example.com", "https://fonts.example.com"],
  "dependencies_confirmed": true
}
```

The allowlist is empty by default. Each dependency gets a scan-specific DNS
pin and uses the same byte, request and execution limits as the main site.
Only public scripts, stylesheets, fonts and images may use those origins.
The fetcher checks response media types and respects the server's CORS
policy. It sends no browser cookies or authorization headers. A public asset
can follow up to three redirects within the exact HTTPS origins approved for
that scan. Every hop uses its own pre-approved DNS pin and counts toward the
shared request limit. Chromium applies the page's CSP and the asset's CORS
policy to the actual redirect and uses the final URL for relative imports.
Unapproved destinations are blocked and reported by origin alone. Review an
origin before approving it for a new scan. Authentication APIs, credential-bearing
asset URLs, and redirect loops are blocked. Revoking the website cancels
in-flight dependency requests, including redirected ones. The allowlist is
discarded when the inspection ends.

The dynamic report records the observed load event when it occurs, whether
the viewport settled, and which resources were blocked or failed. The bounded
readiness window starts when the document commits. It checks parsing, visible
loading states, font activity, changes in visible content, and outstanding requests. A successful HTTP response can still leave the page at a loading or
sign-in screen. For the private stack and a scoped smoke test, see
[Azure deployment](../docs/deployment.md).

## Generate regression tests

The **regression fixture** in `fixture/regression/` ships two trees — `buggy/`
and `corrected/` — plus `cases.json`, which lists the eight bug classes each tree
is built to contain. Serve the buggy tree and ask the API to turn its bugs into
tests. Keep the trailing slash off `/index.html` so the file server serves it
directly.

```sh
python -m http.server 8766 --bind 127.0.0.1 --directory fixture/regression/buggy
```

```sh
curl -fsS http://127.0.0.1:8765/api/v1/regression \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://127.0.0.1:8766/index.html","permission_confirmed":true,"max_depth":1,"max_pages":10}' \
  -o suite.json
```

Print the counts, the generated tests and the ready-to-download TypeScript.

```sh
python - <<'PY'
import json
from pathlib import Path

suite = json.loads(Path("suite.json").read_text())
print(f"{suite['generated']} tests, {suite['unsupported']} unsupported")
for test in suite["tests"]:
    print(test["test_id"], test["generation_status"], test["title"])
Path("regression.spec.ts").write_text(suite["playwright_source"])
print(suite["playwright_source"])
PY
```

`playwright_source` is a complete `@playwright/test` file. Run it from a Node
project that has `@playwright/test` installed with
`npx playwright test regression.spec.ts`. Replay the same generated test against
the corrected tree by pointing the fixture server at `fixture/regression/corrected`;
the test must fail on the buggy tree and pass on the corrected one.

## How a scan works

1. `app/main.py` checks local access, the JSON body, permission and request limits.
   `app/models.py` defines the Pydantic request and response types.
2. `app/policy.py` matches the exact origin (scheme, hostname and port) against
   server settings **before** looking up any address. For a non-fixture site, all
   IPv4 answers must be public unicast addresses. One validated address is used
   for the entire scan so a DNS change cannot redirect later requests.
3. `app/scanner.py` starts a fresh offline Chromium context. Playwright sends
   browser requests to `app/network.py`. It checks each request, fetches allowed
   resources through HTTPX at the pinned address, and supplies the actual bytes
   to Chromium. HTTPS keeps the original hostname for certificate verification.
4. Playwright listens for errors, waits for the page's `load` event, reads the
   rendered page and captures a 1440 × 900 PNG. Context managers close the
   browser and HTTP client on completion, error or cancellation.

| JSON field | Meaning |
| --- | --- |
| `url`, `title`, `status_code` | Page URL, title (up to 512 characters) and main HTTP status |
| `internal_links` | Up to 100 unique same-origin links from the rendered document. Only the crawler follows links. |
| `javascript_errors` | Up to 50 uncaught page errors, each capped at 500 characters |
| `failed_requests` | Up to 50 HTTP errors, transport failures or blocked requests with URL, method, optional status and error |
| `load_duration_ms` | Time from navigation through `load`, including the local request checks and excluding browser startup and screenshot capture |
| `screenshot_base64` | Base64-encoded PNG of the visible viewport, only for `/scan` |

A successfully captured error page can return API status 200 with a page
`status_code` of 404. A failed scan returns a JSON `detail` message. Common API
statuses include 403 for policy or permission, 411/413/415/422 for invalid input,
429 for a busy scanner or rate limit, 502 for a browser or connection failure,
and 504 for a timeout.

## How a crawl works

All testing endpoints require a URL and the boolean `permission_confirmed`. The crawler
accepts two more fields. The server rejects unknown fields, strings in place of
integers and values outside these ranges with HTTP 422.

| Option | Default | Range | Meaning |
| --- | --- | --- | --- |
| `max_depth` | 2 | 0–4 | Number of links from the starting page. Zero checks only that page. |
| `max_pages` | 10 | 1–20 | Total page attempts, including the starting page and failed navigations. |

`app/crawler.py` uses a first-in, first-out queue. It visits every page at a
given depth before moving deeper (breadth-first search). A visited set marks
each URL when it enters the queue, so loops and duplicate links cannot schedule
it twice. Fragments such as `#setup` are ignored and query strings are kept.
Every link is checked against the approved origin again on the server.

One Chromium process serves the crawl. Each visit starts with fresh cookies,
storage and network handlers. All visits use the original pinned IP address.
The crawler follows rendered links at page load. It does not submit forms, click
buttons or explore hash-based routes. It returns these fields in one response.

| Field | Meaning |
| --- | --- |
| `start_url` | Starting document URL without a fragment |
| `graph.nodes` | Each discovered URL, its shortest depth, state and HTTP status if observed |
| `graph.edges` | Directed `source` and `target` pairs, including cycles and links to unchecked pages |
| `pages` | Observations in visit order for pages that loaded, including HTTP error pages. The URL identifies the requested document even if a script changes browser history. |
| `findings` | Issues with kind, affected URL, message, optional HTTP status and the first shortest path to the page where each occurred |
| `limits_reached` | Bounds that prevented more work, drawn from `max_depth`, `max_pages`, `requests` and `bytes` |
| `requests_used`, `response_bytes` | HTTP request attempts charged by the network policy and raw response body bytes accepted across all pages and assets |

A node starts as `discovered`. A completed visit is `scanned`, even for a 404.
An unsuccessful visit can be `blocked` by policy, `failed` by a browser or
connection error, or `limited` by the shared network budget. Unchecked pages
have no status and never count as broken links. If the starting navigation is
blocked or fails, the API returns an error. A failed child can be recorded while
the crawl continues.

Linked documents returning 404 or 410 produce `broken_link`. Other HTTP errors,
including missing assets and a 404 on the starting page, produce `http_error`.
The crawler also reports `javascript_error`, `network_error` and `blocked_request`.
For an asset failure, the path ends at the page requesting it and the finding
URL identifies the asset. The first occurrence of each kind, URL, status and
message combination is kept. Individual page observations retain repeated events.

## How a simulation works

Choose one `persona` per call. The following behaviors run on the included
trail library at `/personas/`, including its trailing slash.

| Persona | What it does |
| --- | --- |
| `normal` | Clicks the two disclosure buttons in seeded order, checks their expanded state and follows a discovered Help or Browse link. |
| `impatient` | Clicks Preview twice in rapid succession under 600 ms response delay, checks for overlapping requests and waits for the result. |
| `confused` | Fills a malformed email, clears the field, checks native validation and leaves for Help without submitting. |
| `keyboard` | Checks which controls can receive focus, presses Tab and compares the focus sequence with document order. Looks for outlines or shadows. |
| `mobile` | Uses a 390 × 844 touch viewport, measures horizontal overflow, checks control centers for obstructions and taps a permitted disclosure. |
| `slow_network` | Delays delivery of each permitted response by 800 ms. Checks for feedback while Preview is pending and for content after completion. |

The optional integer `seed` defaults to 0 and can be 0 through 4294967295. It
controls choices within a run. Repeat the same request on the same fixture to
replay the action sequence. Browser timings and screenshots can vary.
`max_actions` defaults to 16 and accepts integers from 1 through 20. It counts
the initial open, inspections, individual inputs, waits and any follow-up visit.
The API rejects custom selectors, scripts, form values and network overrides.

### Reading a result

- `actions` lists each numbered step, source URL, target, optional value and
  any checks with `expected`, `actual` and `passed`. A failed check creates a
  finding. The step number orders actions without depending on wall-clock time.
- `pages` contains the mode, viewport, up to 100 discovered controls, the
  scanner's page observation and a final base64 PNG for each completed visit.
  Browser errors continue to be collected during interactions.
- `findings` includes interaction, accessibility, layout and loading issues
  alongside the crawler's HTTP, browser and network findings and their paths.
- `limits_reached` identifies a shortened run (`actions`, `requests` or `bytes`).
  `requests_used`, `response_bytes` and `latency_ms` describe the network budget
  used and the delay applied per response.

### What is allowed

`app/personas/controls.py` discovers controls from the rendered DOM. Active
input requires the exact approved loopback fixture URL **and** a SHA-256 match
between the served HTML and the server's copy of `fixture/personas/index.html`.
The server then grants specific actions to reviewed controls. Keep that file
under code review. Any other approved page runs in `inspection_only` mode.
It can provide screenshots, browser events, control discovery and passive
checks. Some personas will only record opening the page in this mode.

`behaviors.py` implements the six strategies. `session.py` enforces permissions
and records each step. After discovery, the only permitted in-page request is
the fixture's static preview JSON. No persona submits forms or activates
purchase, payment or deletion controls. Navigation uses at most one reviewed
link in a fresh context with the original pinned IP. Link handlers do not run.
`engine.py` shares the scanner's browser, crawler helpers and one network budget
for the journey. Disconnecting the client cancels the simulation and closes
Chromium. The usual deadline also applies.

Focus styling, document order and center-point hit testing are heuristics.
Review findings against the screenshots. Mobile uses Chromium emulation and
the network delay models latency only. Late events after capture may be missed.

## How regression test generation works

`app/regression/` converts each genuine `BugFinding` from the Phase 4 engine into
a Playwright test. It is offline and deterministic: there is no model, no network
call and no code generation from free text. A test is *structured data*, not a
program, so MIRROR can never execute generated code it did not review.

| Module | Responsibility |
| --- | --- |
| `models.py` | Typed Pydantic contracts: `GeneratedTest`, `Locator`, `RegressionAction`, `RegressionAssertion` and the closed `ActionKind` / `AssertionKind` enums. |
| `locators.py` | Deterministic locator selection. Ranks a stable test id, an accessible role/name, an associated label, a stable element id, then a constrained CSS selector. Never invents DOM information. |
| `templates.py` | One template per supported bug class. Builds the actions, assertions and preconditions for a category, or explains why the finding is unsupported. |
| `actions.py` | Validates that a test only uses known action/assertion kinds with the payloads they require. |
| `generator.py` | Ties the above together and produces `GeneratedTest` objects with a deterministic id (`regression-<category>-<fingerprint>`). |
| `replay.py` | The controlled replay executor. A fixed interpreter that performs the recorded structured actions against an approved local fixture and evaluates the assertions. |
| `export.py` | Renders a `@playwright/test` TypeScript file and a JSON export, escaping every untrusted string and stripping URL credentials. |
| `benchmark.py` | Measures supported/generated/executable tests, reproduction and corrected-pass rates, unsupported cases and duration — from real runs, never fabricated. |
| `api.py` | The `RegressionRequest` / `RegressionSuite` contracts and `build_suite`, the only FastAPI-facing part. |

Supported classes include broken internal links, HTTP response failures, uncaught
JavaScript exceptions, obstructed interactive elements, mobile viewport overflow,
missing accessible names, keyboard navigation problems, form validation failures,
interrupted user journeys and repeated interaction problems. A finding whose
evidence cannot support a reliable assertion is marked `unsupported` and carries
the reason in `unsupported_conditions` — MIRROR never invents a selector,
reproduction step or expected behavior.

### Replay is data, never code

`ReplayExecutor` opens one approved loopback fixture in a locked-down Chromium
context and performs only the actions the test records, in order, using the same
`app/scanner.py` and `app/network.py` guards as a scan. It reports four outcomes:
`passed`, `failed`, `unsupported` or `inconclusive`. A recorded action that
cannot be performed (for example, a timeout while waiting for a control) is
`inconclusive`, not `failed`, because the environment — not the site — is at
fault. Buggy and corrected fixtures are served from the same origin by swapping
the document root, so a test generated against the buggy build is replayed
completely unchanged against the corrected build.

## Safety and current limits

- The server **denies all targets by default**. `MIRROR_FIXTURE_PORT` is the
  only operator-configured loopback exception. Use it exclusively with the trusted local fixture.
  The separate demo API uses an internally owned loopback server.
  For other approved sites, an operator can set `MIRROR_ALLOWED_ORIGINS` to a
  comma-separated list of bare HTTP(S) origins, such as `https://staging.example.invalid`.
  Wildcards, credentials and IPv6 literals are unsupported. Restart after changing
  settings. Clients cannot change that list. Dynamic registration has separate, per-request authorization.
- Each scan, crawl or simulation stays on its original origin, even if others are approved.
  Only GET and HEAD are sent. Dynamic inspections can follow up to three same-origin entry
  redirects. Supply the final URL for other redirects. Extra document navigations, frames,
  service workers, WebSockets and compressed responses are blocked.
  Third-party assets and some apps that detect offline mode may render differently.
  Late activity after capture can be missed.
- Requests must come from loopback. Browser submissions are disabled. Use one
  worker for one shared slot, five live starts and twelve demo starts per rolling
  minute. The JSON body is limited to 4 KiB and the URL to 2,048 characters.
- A single crawl, scan or persona allows 40 HTTP requests, 2 MiB per resource and 8 MiB
  of response bodies in total. These limits include page assets and do not
  reset between pages. A crawl can return a partial graph when a limit is hit.
  HTTP operations time out after 5 seconds of inactivity. Browser operations
  default to 10 seconds. One 15-second deadline covers approval, browser startup
  and all visits of a live run. The demo uses a 180-second deadline for a
  complete request and 15 seconds for a practice persona. Its full replay is
  a fixed batch of separate bounded crawls and test executions. If the deadline
  expires, the API cleans up and returns 504 without a report.
- Non-fixture scans require Chromium's process sandbox. The trusted fixture uses
  Playwright's default sandbox setting for compatibility with development containers.
  Permission confirmation is an attestation. This local tool has no user
  authentication or ownership verification. Keep it isolated and use only trusted
  sites. Application checks alone cannot replace network and OS isolation.

## Run the tests

From `backend/` with the virtual environment active, run `python -m pytest -q -W error`.
The tests start temporary loopback servers on free ports. They use real Chromium
to check page data, screenshots, traversal order, graph edges, issue paths,
deduplication, every persona, seeded replay, prohibited actions, cumulative
limits, failure handling, cancellation, timeouts and cleanup. A second
server records unexpected traffic. DNS and public-address checks use test doubles
so no public site is scanned. The manual servers above are unnecessary.

The Phase 5 suite adds `tests/test_regression_generation.py` (browser-free:
locator selection, unsupported marking, escaping, action/assertion validation and
export structure) and `tests/test_regression_replay.py` (browser-backed: every
`cases.json` case must fail on the buggy fixture and pass on the corrected one,
plus the `unsupported`, `inconclusive`, browser-cleanup and per-test-isolation
paths). The replay file needs Chromium, so it runs in CI; the browser-free file
runs anywhere.
