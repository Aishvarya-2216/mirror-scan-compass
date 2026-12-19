# MIRROR production scanner benchmark

The suite covers 50 controlled HTTPS sites across React, Vue, Preact, Lit and Alpine. It uses three runs per site, a desktop viewport, a 30-second maximum requested render wait, axe, and three pages across at most two link levels. Each phase includes 450 expected page observations.

A scan succeeds when all expected routes appear in the complete graph with the expected HTTP status, have settled rendering and the fixture-ready title, and produce valid screenshot bytes and completed axe audits. The expected broken-link documents return HTTP 404.

Detection counts use unique confirmed categories or axe rules per scan against frozen fixture labels. Missing reports contribute false negatives where labels exist. The combined score counts native and axe signals separately. Memory is a sampled scanner-cgroup peak per request. Screenshot reliability uses scans with valid image signatures on every expected page.

| Metric | Baseline | Candidate |
| --- | --- | --- |
| Revision | ee479b6e0c34 | 44f348a3fd51 |
| Scanner API reports | 150/150 (100.00%) | 150/150 (100.00%) |
| Successful scans | 150/150 (100.00%) | 150/150 (100.00%) |
| All routes rendered | 150/150 (100.00%) | 150/150 (100.00%) |
| All screenshots captured | 150/150 (100.00%) | 150/150 (100.00%) |
| Complete route graphs | 150/150 (100.00%) | 150/150 (100.00%) |
| All axe audits completed | 150/150 (100.00%) | 150/150 (100.00%) |
| Scans with a timeout | 0/150 (0.00%) | 0/150 (0.00%) |
| Expected routes scanned with correct HTTP status | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected pages rendered | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected page screenshots captured | 450/450 (100.00%) | 450/450 (100.00%) |
| Expected page axe audits completed | 450/450 (100.00%) | 450/450 (100.00%) |
| Scanner HTTP statuses | `200` × 150 | `200` × 150 |
| Document HTTP statuses | `200` × 435, `404` × 15 | `200` × 435, `404` × 15 |
| Timeout events by stage | None | None |
| Scan duration p50 / p95 / max | 9.71 / 10.57 / 10.82 s | 9.74 / 10.51 / 10.74 s |
| Scanner memory p50 / p95 / max | 250.23 / 257.99 / 262.25 MiB | 250.33 / 258.21 / 262.26 MiB |
| Memory samples available | 150 | 150 |
| Confirmed native precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Confirmed native TP / FP / FN | 60 / 0 / 0 | 60 / 0 / 0 |
| Axe precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Axe TP / FP / FN | 30 / 0 / 0 | 30 / 0 / 0 |
| Combined precision / recall / F1 | 100.00% / 100.00% / 100.00% | 100.00% / 100.00% / 100.00% |
| Combined TP / FP / FN | 90 / 0 / 0 | 90 / 0 / 0 |
| Meets every 95% threshold | Yes | Yes |

## Candidate change

| Acceptance metric | Percentage points |
| --- | ---: |
| successful scan | +0.00 |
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
| react | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| vue | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| preact | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| lit | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |
| alpine | 30/30 (100.00%) | 30/30 (100.00%) | 100.00% | 100.00% |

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

## Provenance

The measured baseline scanner at `ee479b6` matches the backend and production Compose definitions at deployed revision `2e9dd5b`. The candidate scanner revision was `44f348a`.

[Baseline Docker run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50195095180) · [Candidate Docker run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50207342400) · [Live release gate and blockers](live-compatibility.md)
