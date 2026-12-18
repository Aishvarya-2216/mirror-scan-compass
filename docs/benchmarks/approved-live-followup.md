# MIRROR production follow-up with approved dependencies

**The live release gate failed.** The final measured revision is `362322d8a2afbdc60001eb0038c9c877a3178d8d`. The Azure release at `2e9dd5b5bdc0a5513580c1ef5e984605b8496f07` was left in place.

## Matched live rounds

Each round used the same five approved entries across four websites. Real Chromium ran in the production scanner container on GitHub-hosted Linux, with the signed dynamic-egress Compose overlay. The desktop profile used at most four pages and depth one, a 12-second readiness cap, screenshots, and axe. Scans ran serially with 15 seconds between entries.

| Metric | First approved round | Evidence diagnostics | Reduced-resolution capture | Live compositor capture | Visible content verification | Custom progress recognition |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Scanner API reports | 5/5 | 10/10 | 9/10 | 10/10 | 10/10 | 10/10 |
| Strict eligible completion | 0/5 | 0/10 | 0/10 | 0/10 | 0/10 | 0/10 |
| Scanner execution complete | 5/5 | 8/10 | 7/10 | 8/10 | 10/10 | 8/10 |
| Verified settled eligible pages | 1/9 | 0/18 | 0/17 | 2/28 | 2/18 | 2/28 |
| Eligible page screenshots | 9/9 | 16/18 | 14/17 | 24/28 | 18/18 | 24/28 |
| Eligible page axe audits | 9/9 | 18/18 | 16/17 | 24/28 | 18/18 | 24/28 |
| Discovered or requested routes without evidence | 0 | 0 | 1 | 4 | 0 | 4 |
| Verified authentication-required pages | 0 | 0 | 0 | 0 | 0 | 0 |
| Policy-restricted scan attempts | 4 | 8 | 7 | 8 | 8 | 8 |
| Failed scan attempts | 0 | 0 | 1 | 0 | 0 | 0 |
| API / readiness / operation timeouts | 0 / 0 / 0 | 0 / 0 / 2 | 0 / 0 / 2 | 0 / 2 / 2 | 0 / 2 / 2 | 0 / 2 / 2 |
| p95 latency | 20.41 s | 25.46 s | 25.51 s | 20.29 s | 24.22 s | 20.21 s |
| p95 sampled cgroup memory | 426.66 MiB | 452.51 MiB | 455.50 MiB | 649.16 MiB | 458.22 MiB | 675.72 MiB |
| Captured screenshots on visited pages | 9/9 | 16/18 | 14/16 | 24/24 | 18/18 | 24/24 |
| Original seven audit labels TP / FP / FN | Unavailable | 10 / 0 / 0 | 8 / 0 / 2 | 10 / 0 / 0 | 10 / 0 / 0 | 10 / 0 / 0 |

A strict pass requires verified visible content and settled HTTP 2xx pages, complete coverage, a screenshot, and an axe audit. A genuine HTTP 404 remains a website defect and fails the strict gate. Scanner execution is scored separately from that defect. Failed attempts remain in the all-entry denominator. A completely failed entry still contributes its requested page to the eligible-page denominator. No authentication-required exclusions were used. A readiness timeout can also appear in operation timings, so these columns should not be summed.

The exact origin allowlist was applied per site. Tests sent no writes, credentials or sign-in requests to the targets. All external origin suggestions are in the raw results. No additional websites or unapproved dependencies entered the benchmark.

The final primary runs captured 24/24 screenshots and completed 24/24 axe audits on visited pages. The four discovered frontier observations remain in the strict denominators. All 11 browser sessions closed successfully, including the continuation. The ten-attempt p95 is the largest observed value. The highest sampled scanner-cgroup peak came from the second SenTinal run, which visited four pages compared with one in the first approved round.

## Final live observations by entry

| Round | Entry | API | Observed / discovered pages | Settled visible 2xx pages | Evidence screenshots / axe | Duration | Strict outcome |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | MIRROR | 200 | 4/4 | 1 | 4 / 4 | 20.21 s | incomplete |
| 1 | ExpenseAI | 200 | 1/1 | 0 | 1 / 1 | 13.24 s | policy restricted |
| 1 | SenTinal | 200 | 4/6 | 0 | 4 / 4 | 15.44 s | policy restricted |
| 1 | SplitSetGo | 200 | 2/2 | 0 | 2 / 2 | 7.54 s | policy restricted |
| 1 | SplitSetGo dashboard | 200 | 1/1 | 0 | 1 / 1 | 3.96 s | policy restricted |
| 2 | MIRROR | 200 | 4/4 | 1 | 4 / 4 | 19.58 s | incomplete |
| 2 | ExpenseAI | 200 | 1/1 | 0 | 1 / 1 | 13.15 s | policy restricted |
| 2 | SenTinal | 200 | 4/6 | 0 | 4 / 4 | 14.62 s | policy restricted |
| 2 | SplitSetGo | 200 | 2/2 | 0 | 2 / 2 | 7.32 s | policy restricted |
| 2 | SplitSetGo dashboard | 200 | 1/1 | 0 | 1 / 1 | 3.81 s | policy restricted |

### Independently verified URL labels

Separate read-only HTTP probes labelled three deployed GitHub Pages routes as genuine 404s, the two alternate SplitSetGo media URLs as HTML responses, and two healthy reference URLs. The media checks requested at most 1 KiB. The primary SplitSetGo MP4 returned HTTP 206 and `video/mp4`, with a total size of 49,875,975 bytes. Document detection requires a confirmed finding for the exact URL. The first round captured document statuses without detector findings, so its detection score is unavailable. Repeated scores count repeated decisions on the same seven URLs. The scores describe this audited subset and the raw findings include other suspected, inconclusive and policy-blocked observations.

### Observed release blockers

- The deployed MIRROR Pages routes `/results`, `/dashboard` and `/scan/new` returned HTTP 404 while serving the client application. The independently hosted isolated build served all four checked routes at HTTP 200 with visible main content and no horizontal overflow at 320 and 1440 pixels. An unknown route still returned 404. Preview observations are separate from the live score.
- ExpenseAI, SenTinal and SplitSetGo attempted `POST /v1/dev_browser` during Clerk initialization. The scanner blocked those requests before egress, to preserve anonymous passive inspection. Approving a dependency origin only approves passive resource fetches. A verified sign-in page or HTTP 401 is required to classify the target as authentication-required.
- SplitSetGo's public homepage displayed its hero and navigable controls. The direct dashboard capture remained blank. Its two alternate video URLs were genuine MIME defects, and the scanner kept bounded samples for the primary video. One of two final homepage attempts still had a Clerk script transport error after the bounded retry. The retry recovered the other attempt. Clerk initialization remained policy-restricted in both.
- Independent SenTinal probes returned HTTP 404 for `/dashboard`, `/scanner`, `/threats`, `/models` and `/monitor`. The final Chromium run recognized the custom startup progress indicator and discovered all five links. Both homepage captures showed navigation above a blank main area. The DOM visibility flag was true on those partial reports, and neither qualified as settled.

The local Pages build reproduced the screenshot stall with the previous capture implementation. The live compositor streamed a 900-pixel-wide frame including the visible animated hero. The measured live homepage captures took 208 and 263 milliseconds after two earlier screenshot timeouts around five seconds. The scanner samples one frame, stops streaming, and keeps a bounded direct-capture fallback. The exact screenshot hashes, file references, stages and resource causes from the Docker attempts are in the raw evidence.

### Expanded detection and continuation

The seven matched live URL labels scored 100.00% precision, 100.00% recall and 100.00% F1 on the final primary attempts. The expanded set covers all five independently probed SenTinal URLs, including previously unvisited frontier routes. Expanded primary results were 16 true positives, 0 false positives and 4 false negatives, or 100.00% precision, 80.00% recall and 88.89% F1. A labelled defect omitted from the primary route evidence counts as a false negative.

The optional continuation in the final round runs once per page-limited attempt. Its evidence remains outside the primary profile's metrics.

- SenTinal continuation returned HTTP 200 from the scanner API in 3.45 seconds and brought coverage to 6/6 discovered pages. The newly inspected `/models` and `/monitor` both returned HTTP 404 and produced screenshots and completed axe audits.
- Including completed continuation evidence, the expanded label score was 100.00% precision, 90.00% recall and 94.74% F1.

### Gate results

- Eligible complete scans — failed.
- Eligible content verified pages — failed.
- Eligible page screenshots — failed.
- Eligible page accessibility — failed.
- P95 under 20 seconds — failed.
- Zero timeouts — failed.

[Raw live evidence, metrics and independent probes](approved-live-followup.json) · [First approved round](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50225400329) · [Evidence diagnostics](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50226630474) · [Reduced-resolution capture](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50228152499) · [Live compositor capture](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50228651503) · [Visible content verification](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50230194158) · [Custom progress recognition](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50231221750) · [Historical comparison before dependency approval](live-compatibility.md)

## Controlled benchmark and deployment

The controlled evidence retains the frozen 50-site, three-repetition suite and reports all 450 expected route observations. The live release decision is independent of the controlled thresholds.

[Controlled results](approved-live-controlled.md) · [Raw controlled data](approved-live-controlled.json) · [Production Docker benchmark](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50231238158) · [CI on the measured scanner](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50231221775)

[Azure RunShellScript commands for a reviewed release](../deployment.md#azure-runshellscript-for-a-reviewed-dynamic-release). Deploy uses the full reviewed SHA on `main` after the gates pass. The rollback uses the unchanged Azure release SHA above.
