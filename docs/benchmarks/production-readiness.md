# MIRROR production scanner benchmark

The suite covers 50 controlled HTTPS sites across React, Vue, Preact, Lit and Alpine. It uses three runs per site, a desktop viewport, a 30-second maximum requested render wait, axe, and three pages across at most two link levels. Each phase includes 450 expected page observations.

A scan succeeds when all expected routes appear in the complete graph with the expected HTTP status, have settled rendering and the fixture-ready title, and produce valid screenshot bytes and completed axe audits. The expected broken-link documents return HTTP 404.

Detection counts use unique confirmed categories or axe rules per scan against frozen fixture labels. Missing reports contribute false negatives where labels exist. The combined score counts native and axe signals separately. Memory is a sampled scanner-cgroup peak per request. Screenshot reliability uses scans with valid image signatures on every expected page.

| Metric | Baseline | Candidate |
| --- | --- | --- |
| Revision | f52a21dcb474 | ee479b6e0c34 |
| Scanner API reports | 150/150 (100.00%) | 150/150 (100.00%) |
| Successful scans | 135/150 (90.00%) | 150/150 (100.00%) |
| All routes rendered | 150/150 (100.00%) | 150/150 (100.00%) |
| All screenshots captured | 150/150 (100.00%) | 150/150 (100.00%) |
| Complete route graphs | 135/150 (90.00%) | 150/150 (100.00%) |
| All axe audits completed | 150/150 (100.00%) | 150/150 (100.00%) |
| Scans with a timeout | 0/150 (0.00%) | 0/150 (0.00%) |
| Expected routes scanned with correct HTTP status | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected pages rendered | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected page screenshots captured | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected page axe audits completed | 450/450 (100.00%) | 450/450 (100.00%) |
| Scanner HTTP statuses | `200` × 150 | `200` × 150 |
| Document HTTP statuses | `200` × 435, `404` × 15 | `200` × 435, `404` × 15 |
| Timeout events by stage | None | None |
| Scan duration p50 / p95 / max | 9.71 / 10.72 / 11.00 s | 9.71 / 10.57 / 10.82 s |
| Scanner memory p50 / p95 / max | 249.50 / 258.56 / 262.64 MiB | 250.23 / 257.99 / 262.25 MiB |
| Memory samples available | 150 | 150 |
| Confirmed native precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Confirmed native TP / FP / FN | 60 / 0 / 0 | 60 / 0 / 0 |
| Axe precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Axe TP / FP / FN | 30 / 0 / 0 | 30 / 0 / 0 |
| Combined precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Combined TP / FP / FN | 90 / 0 / 0 | 90 / 0 / 0 |
| Meets every 95% threshold | No | Yes |

## Candidate change

| Acceptance metric | Percentage points |
| --- | ---: |
| successful scan | +10.00 |
| screenshots | +0.00 |
| confirmed native precision | +0.00 |
| confirmed native recall | +0.00 |
| axe precision | +0.00 |
| axe recall | +0.00 |
| combined precision | +0.00 |
| combined recall | +0.00 |

## Baseline cohorts

| Framework | Complete scans | Screenshots | Confirmed precision | Confirmed recall |
| --- | --- | --- | --- | --- |
| react | 27/30 (90.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| vue | 27/30 (90.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| preact | 27/30 (90.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| lit | 27/30 (90.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| alpine | 27/30 (90.00%) | 30/30 (100.00%) | 100.00% | 100.00% |

### Observed incomplete scans and label mismatches

- **redirect** — 15 incomplete scans, 0 detection mismatches. Observed incomplete route graph × 15.

## Candidate cohorts

| Framework | Complete scans | Screenshots | Confirmed precision | Confirmed recall |
| --- | --- | --- | --- | --- |
| react | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| vue | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| preact | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| lit | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| alpine | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |

The companion JSON contains every attempt, including per-route evidence, label mismatches and sanitized operation timings.
This benchmark covers controlled sites on a production-equivalent Compose deployment. Azure and third-party websites require separate measured validation.

## Cause and fix

Every incomplete baseline scan came from the same-origin entry redirect profile. Chromium rendered all three expected documents. The crawler had stored the root node under the requested URL, so a child page linking back to the final entry URL created a second root node. The three-page scan left the duplicate pending and triggered a page-limit warning. In all 15 affected runs, the graph reported three scanned nodes and four discovered nodes.

The crawler now remembers the final, scope-validated entry route in its server-side checkpoint. Backlinks to that exact route no longer create a duplicate node. A browser integration regression verifies that the behavior survives continuation and preserves a distinct route with different query parameters. All 15 redirect workloads completed in the rerun.

## Evidence and reproduction

- The setup trial ended before any scans. Docker could not create nested mount points under the fixture service's read-only bind mount. Staging the driver, bundles and certificate in one mount resolved startup before the measured baseline. [Setup trial](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50193814426)
- The baseline benchmark commit added the harness to the unchanged scanner at `d9611f23a8fd`. [Baseline Docker run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50194161954)
- The candidate used the same fixtures, labels, resource limits and render settings. Each shard checked authenticated access, metadata-address refusal and signed-proxy scope enforcement before scanning. [Candidate Docker run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50195095180)
- The standard CI deployment job covers the authenticated gateway, private networking, scanner recovery and continuation. [Candidate CI](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50195095291)
- The Azure command starts a disposable copy of the release stack with the controlled fixtures. [Azure validation instructions](../production-scanner-benchmark.md)
