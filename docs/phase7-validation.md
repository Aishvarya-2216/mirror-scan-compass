# Phase 7 validation report

MIRROR is ready for a supervised **local demonstration**. External validation is pending. No approved external targets were configured. The browser runs used only loopback fixtures. The review covers this application and its automated tests. These measurements cannot certify security or predict accuracy on other sites.

[Recorded samples, predictions and Playwright outcomes](phase7-results.json) · [Fixture labels](../backend/fixture/validation/labels.json) · [Demo guide](../README.md#show-the-product)

## Measured performance

The comparison uses the merged Phase 6 tree at `5d0d28e` and the updated backend on the same Linux development machine. Both ran sequentially with Python 3.12, Playwright 1.66 and headless Chromium. One warm-up preceded five measured runs per revision. Each requested the buggy index, depth 2, at most 10 pages, a start-page PNG and regression tests. The timer spans backend orchestration and Pydantic JSON serialization. It excludes browser-to-UI transfer, React rendering and user time.

| Median per report | Phase 6 | Phase 7 | Reduction |
| --- | ---: | ---: | ---: |
| Elapsed time | 2,941.4 ms | 1,058.2 ms | 64.0% |
| Uncompressed response JSON | 28,311 bytes | 22,651 bytes | 20.0% |
| Peak Python allocations measured with tracemalloc | 1,816,339 bytes | 898,885 bytes | 50.5% |
| Pages in the graph that were scanned | 2 | 2 | unchanged |
| Chromium launches for this workflow | 3 | 1 | 2 fewer |

Python allocation measurements exclude Chromium and Node processes, OS caches and GPU memory. Timings vary with host load. The same missing document originally produced two findings and two tests. The updated run returned a single broken link and a single test. The smaller payload reflects both deduplication and avoiding repeated evidence. Before the deduplication fix, a separate paired run of the same workload measured 4,480.8 to 1,044.0 ms with two findings in both versions. The main comparison was repeated in full after a workspace restart.

### What changed

- The workbench previously performed a crawl, another scan for its screenshot and another crawl to generate tests. This cost time, consumed extra request budgets and could capture a different document or desktop viewport for a mobile issue. A callback now captures the start page before DOM focus probes. The same crawl supplies the graph, findings and optional suite. The original standalone endpoints remain available.
- A crawl request can opt in with `include_regression: true` on either `/api/v1/crawl` or `/api/v1/demo/scan`. The UI accepts old responses that omit the suite. It keeps completed results if optional follow-up work fails. A practice journey is a distinct, bounded operation on the same reviewed trail library for both trees.
- The FIFO queue, mark-on-enqueue visited set, shared request budget and fresh contexts per document already bounded the BFS. They were retained. Layout coordinates are memoized by graph identity to avoid recomputing them when selecting findings. No independent graph speedup or increase in concurrency is claimed.
- The engine records timing separately from repeatable accuracy scores. The existing determinism check exposed a 0 ms versus 1 ms discrepancy despite identical results. The measured field remains in the full report and in `summary(include_timing=True)`. The score-only summary is stable.

## Browser detection benchmark

The 20 individually authored pages include seven clean controls and 14 expected page/category pairs. The expected defects were written into a separate manifest before the first detector run. They describe the intended page behaviour independently of the implementation. No external reviewer adjudicated the labels. Each page is a separate root with a three-page cap, one link level and a 15-second timeout. The test server closes one connection deliberately and delays one script by 3.3 seconds. The measured run took 24.42 seconds including browser startup, detection and test generation.

A true positive is a reported category on the corresponding labelled case. A false positive is an extra case/category pair. A false negative is a missing pair. A report repeated within a case counts once. Precision is the fraction of predictions that matched. Recall is the fraction of labelled defects found. F1 is their harmonic mean.

| Included observations | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Confirmed and suspected | 13 | 0 | 1 | 100% | 92.86% | 96.30% |
| Confirmed only | 11 | 0 | 3 | 100% | 78.57% | 88.00% |

| Category | TP | FP | FN | Precision | Recall | F1 | Evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Broken link | 1 | 0 | 0 | 100% | 100% | 100% | Portfolio links to unpublished work |
| HTTP error | 1 | 0 | 0 | 100% | 100% | Map returns 404 |
| Network failure | 1 | 0 | 0 | 100% | 100% | Feed image connection closes |
| JavaScript exception | 1 | 0 | 1 | 100% | 50% | 66.67% | Dashboard throws immediately, delayed update missed |
| Obstructed control | 1 | 0 | 0 | 100% | 100% | Sale overlay covers a cart button |
| Missing accessible name | 2 | 0 | 0 | 100% | 100% | Unnamed password field and icon button |
| Keyboard navigation | 1 | 0 | 0 | 100% | 100% | Download control outside tab order |
| Invisible focus | 1 | 0 | 0 | 100% | 100% | Menu with focus indicator disabled |
| Form validation | 1 | 0 | 0 | 100% | 100% | Required hidden registration field accepts empty input |
| Mobile overflow | 1 | 0 | 0 | 100% | 100% | Fixed-width activity card |
| Slow loading | 1 | 0 | 0 | 100% | 100% | Suspected from measured delay |
| Stuck loading | 1 | 0 | 0 | 100% | 100% | Suspected from a visible busy state |

The first run incorrectly flagged a clean button whose focus colour changes. Comparing computed colours before and after focus removed that false positive without changing its label. The evaluator checks a static snapshot. An exception scheduled 2.5 seconds after load was missed. It does not wait indefinitely or click arbitrary controls to improve recall. A low-confidence busy indicator is only a suspicion. A snapshot cannot prove it persists forever. The benchmark includes no independent labels for overlapping pairs, repeated actions or interrupted journeys. Those have separate automated detector and persona tests. The earlier signal-only tests also remain in CI.

## Regression quality

The paired suite covers broken links, HTTP resource failures, JavaScript errors, obstruction, accessible names, tab order, required-field validation and mobile overflow. Eight actual findings produced eight executable specs. The same exported file was run with Playwright Test three times per tree, one worker, no retries, against the same loopback origin with only the reviewed document root changed. Harness errors and timeouts are not counted as reproductions. A flaky test has differing results **within** either tree.

| Metric | Result |
| --- | ---: |
| Generated from paired cases | 8/8 |
| Structurally executable and discovered by Playwright | 8/8 |
| Expected assertion failure on buggy tree | 24/24 |
| Passed on corrected tree | 24/24 |
| Inconsistent across repetitions | 0/8 |
| Unsupported among paired cases | 0/8 |
| Generated on expanded detection suite | 10/13 (76.92%) |

The three unsupported findings in the expanded set concerned timing or focus styling. No corrected counterparts were invented for these pages. Only the paired suite supplies reproduction and corrected-pass rates. Three repetitions cannot rule out rarer failures. Generated tests are a starting point for review. Downloaded TypeScript runs outside MIRROR's network restrictions and keeps the fixture origin, whose port can change when the backend restarts.

## Audit findings and safeguards

| Area | Observation and action |
| --- | --- |
| Approval, SSRF and redirects | Preserved exact server-owned origins, initial DNS checks for exclusively public IPv4 addresses and an IP pinned across the crawl. The HTTP gateway rechecks origin and method for subrequests, refuses redirects and never relays browser cookies or authorization. The frontend rejects URL credentials and malformed input. Both application layers still require permission for live targets. |
| Browser isolation | The browser stays offline behind routed requests, with service workers, extra documents, WebSockets and downloads restricted. GET and HEAD only. Passive scans no longer move DOM focus on arbitrary sites. This prevents scripted focus events during inspection. Focus probes are enabled only by controlled fixture code. Policy blocks stay separate from site defects. |
| Active actions | The new demo persona route accepts only a persona name. Its four trail assets have fixed paths. The engine verifies the exact path, loopback address and HTML digest before allowing its limited actions. The fixed seed is 7 and the cap is 20 actions. Live targets remain inspection-only. The replay executor refuses non-loopback targets before opening Chromium. No endpoint accepts generated source, arbitrary actions or selectors. |
| Resource limits | Live and demo jobs now share a single slot in one worker. Rolling starts are capped separately at five live and twelve demo per minute. A demo scan plus persona consumes two starts. A scan, crawl or persona shares 40 requests and 8 MiB across visits with 2 MiB per resource. The fixed full replay is a batch of distinct bounded crawls and test runs under a 180-second deadline. Live operations and demo personas have 15 seconds. The limits apply within the application. They provide no OS memory or CPU quotas. |
| Cleanup and races | Cancellation used to stop the UI while allowing follow-up work. Abort signals now reach server fetches and FastAPI monitors disconnects for all browser jobs. Cleanup holds the slot through driver shutdown, including a cancellation during startup. Replay resets the buggy root for every test and on exit. App shutdown closes the fixture server. The UI handles replay errors and aborts on unmount. The development server may log a transport AbortError on cancellation. |
| Proxy and privacy | TanStack CSRF protection remains enabled. Requests use fixed loopback destinations, fresh headers, strict schemas and no redirects. Body reads remain within the fetch deadline and decoded data is capped at 16 MiB. Live dashboard metadata stores only the origin. The landing form hands its draft to the workbench in memory. Do not put private URLs in legacy query links. The API does not persist reports. Screenshots, technical messages, URLs and exported files may contain sensitive data. Treat them as private. |
| Evidence and XSS | React renders untrusted text as text. Report links allow HTTP(S) without credentials. Start-page captures are labelled separately from child findings. Typed field values no longer supply accessible names. The name heuristic recognizes common labels and image alternatives. Replay shares the name logic, literal ID escaping and validated control roles. Unsupported reasons are encoded even in generated source comments. |
| Reliability | Fixed the unsupported keyboard timeout argument with an asynchronous deadline. Added typed wait states, browser lifecycle types and locator checks. A document 404 no longer appears again as a failed resource. Loading evidence describes the observed interval. No test was removed. |
| Dependencies | Bun audit initially reported a high-severity ws advisory and a low-severity minimatch advisory. Updated only the affected lock entries, ws 8.21.1 → 8.23.2 and minimatch 11.0.9 → 11.0.12. A subsequent Bun audit reported no known vulnerabilities across 542 checked packages. A pip-audit scan of the development virtual environment flagged its installer, pip 25.0.1. After updating that environment's pip, the rescan reported none. These checks are time-specific and exclude browser and OS vulnerabilities. |

### What was exercised in the product

The headless integration test starts private Uvicorn and Vite processes. It checks the health banner, the start-page crawl, a keyboard journey at 1440 × 900 and a mobile journey at 390 × 844. Each run checks graph levels and an edge, a 404, PNG decoding, exported TypeScript contents, all eight paired outcomes and page width. Additional mobile checks cover the landing-page draft, disabled live submission, depth-limited partial graph, clean tree, loading, cancellation without history writes and a deliberately lost connection. Python tests exercise all six demo personas independently. Mobile checks use Chromium emulation. Physical phones remain untested.

## Authorised external testing

**Pending.** Before any external scan, obtain written scope from the owner for the exact final staging origin, permitted paths, time window, traffic budget and contacts. Confirm that ordinary GET and HEAD requests are safe. If only selected paths are approved, do not use an origin-wide crawler unless the staging server itself enforces those boundaries.

1. Prepare an isolated machine with Chromium sandbox support and an independent outbound firewall. Use a public IPv4 staging target with synthetic data. Keep the backend and frontend private and unset the local fixture port.
2. Configure the exact bare origin in `MIRROR_ALLOWED_ORIGINS` for both processes. Restart with one backend worker. Begin with one page at depth zero and explicitly confirm permission.
3. Review blocked traffic, site errors, resource totals and the owner's monitoring before increasing scope. Stop if load or behaviour is unexpected. Never expand the allowlist to get around blocked third-party assets, private addresses or redirects.
4. Review evidence locally, redact before sharing, remove downloads and session history, clear the approval variables and restart. Active interactions and replay remain restricted to local reviewed fixtures.

No user authentication, ownership verification, multi-tenant isolation or durable audit log exists. Authentication flows, third-party scripts, redirected pages, compressed responses, IPv6-only sites, frames, offline-sensitive apps and delayed SPA updates may give incomplete results. There is no general form submission or destructive-action testing. A proxy exposed to the internet would create an entry point to the scanner even if FastAPI stayed on loopback. Public deployment is outside this phase.

## Verification record

The merged baseline passed 271 backend tests and 132 frontend tests. The updated local checkout passed 292 backend tests in 187.80 seconds with warnings treated as errors, including the actual TypeScript runner. Vitest passed 138 tests in 12 files. Python type checking covered 48 source files. TypeScript checking, the production build and both headless product workflows passed. The build logged an existing bundler warning about `inlineDynamicImports` being ignored when code splitting is configured. No deployment was made.

## Reproduce the checks

After the [quickstart installation](../README.md#run-locally), use the root of the checkout and the activated virtual environment. Run serially on a trusted Linux development host. The test runner is separate from the frontend dependency tree.

```sh
npm test
node_modules/.bin/tsc --noEmit
npm run build
cd backend
python -m pip install mypy==2.4.1
python -m mypy --check-untyped-defs app validation
mkdir -p .ts-runner
printf '%s\n' '{"name":"mirror-ts-runner","private":true,"version":"1.0.0"}' > .ts-runner/package.json
(cd .ts-runner && npm install --no-save @playwright/test@1.66.0 && npx playwright install chromium)
export MIRROR_TS_RUNNER_DIR="$PWD/.ts-runner"
export MIRROR_ALLOWED_ORIGINS="" MIRROR_FIXTURE_PORT=""
python -m pytest -q -W error
python -m validation.accuracy
python -m validation.repeat
python -m validation.performance
python -m validation.workflow
```

For a new paired baseline, run the current `validation/performance.py` with `PYTHONPATH` set to the absolute backend directory of a separate clean Phase 6 checkout. The script detects whether a suite can be returned with the scan. Never compare different machines as a single paired run.
