# Browser mode and continuation readiness

**Live release gate failed.** Measured scanner revision `26094cb54fc9a8f25e7a3d99eff90e393cf8c501`.

The browser modes were tested separately against an isolated HTTPS application in production Compose with a signed egress proxy and Chromium. The live comparison uses Passive Scan on the same five authorized entries across four sites, with two repetitions per revision. Both live profiles use a desktop viewport, a 12-second readiness cap, depth one, screenshots and axe. The candidate can use two reserved continuation pages within its single scan budget, bringing the page cap from four to six. The strict eligibility, readiness and detection scoring rules are unchanged.

| Metric | Previous primary profile | Automatic continuation |
| --- | ---: | ---: |
| Scanner API reports | 10/10 | 10/10 |
| Strict live scan completion | 0/10 | 0/10 |
| Scanner execution completeness | 8/10 | 10/10 |
| Verified settled eligible pages | 2/28 | 2/28 |
| Screenshot coverage | 24/28 | 28/28 |
| Accessibility coverage | 24/28 | 28/28 |
| Requested or discovered routes left unobserved | 4 | 0 |
| API timeouts | 0 | 0 |
| Readiness timeouts | 2 | 2 |
| Timed-out operation observations | 2 | 2 |
| Live p95 latency | 20.21 s | 20.34 s |
| Live p95 sampled scanner-cgroup memory | 675.72 MiB | 658.62 MiB |
| Expanded independent detection precision | 100.00% | 100.00% |
| Expanded independent detection recall | 80.00% | 100.00% |
| Expanded independent detection F1 | 88.89% | 100.00% |

Genuine target HTTP 404s remain in the strict denominator and are separately counted as confirmed website defects. Missing pages also remain in the denominator. Detector accuracy covers the independently labelled document and media URLs and does not extrapolate to general-purpose live detection. The browser modes have no separate live accuracy claim.

## Live observations

| Round | Entry | Observed / discovered | Strict outcome | Target defects |
| ---: | --- | ---: | --- | ---: |
| 1 | https://aishvarya-2216.github.io/mirror-scan-compass/ | 4/4 | incomplete | 3 |
| 1 | https://expense-ai-zy2n.vercel.app/ | 1/1 | policy restricted | 0 |
| 1 | https://sen-tinal-malware-detection-app.vercel.app/ | 6/6 | policy restricted | 5 |
| 1 | https://splitsetgo.vercel.app/ | 2/2 | policy restricted | 2 |
| 1 | https://splitsetgo.vercel.app/dashboard | 1/1 | policy restricted | 0 |
| 2 | https://aishvarya-2216.github.io/mirror-scan-compass/ | 4/4 | incomplete | 3 |
| 2 | https://expense-ai-zy2n.vercel.app/ | 1/1 | policy restricted | 0 |
| 2 | https://sen-tinal-malware-detection-app.vercel.app/ | 6/6 | policy restricted | 5 |
| 2 | https://splitsetgo.vercel.app/ | 2/2 | policy restricted | 2 |
| 2 | https://splitsetgo.vercel.app/dashboard | 1/1 | policy restricted | 0 |

## What held the live gate

- MIRROR's homepage showed its controls and animated hero in the captured browser. Its three deployed internal routes still served HTTP 404 fallbacks.
- ExpenseAI stayed on its loader in both rounds until the 12-second readiness cap. SenTinal exposed all five internal links and the scanner visited each in both rounds. All five returned HTTP 404. Its homepage capture showed navigation above a blank main area despite a positive DOM text signal, and the scan correctly remained partial.
- SplitSetGo's public hero rendered and its dashboard still showed a blank viewport. Two alternate media URLs returned HTML and its primary MP4 returned a valid bounded range. One Clerk GET transport failure was recorded on each public homepage run after the bounded retry. The inspected Clerk SDKs also attempted `POST /v1/dev_browser`, which passive transport refused before egress.

All 28 archived screenshot hashes and all ten browser closures were verified. The controlled fixture with 50 HTTPS sites spans React, Vue, Preact, Lit and Alpine, including healthy and intentionally broken pages. Additional public targets need approval.

## Isolated browser diagnostics and deployment

The signed Docker fixture runs the anonymous cookie hydration, route continuation, ownership challenge, disposable session, and refused bootstrap checks. Separate policy tests cover exact origin and request-path restrictions and expired profile handling. Real Clerk development-browser POST remains disabled pending an approved disposable instance. The benchmark used neither test credentials nor newly approved public origins. The independently served Pages preview verified all four existing deep links at 320 and 1440 pixels and returned a genuine 404 for an unknown path. The candidate build verifies the same published directory paths. Deployed 404s and invalid media are recorded as target defects.

The frozen benchmark reported 150/150 scans, 450/450 screenshots and axe audits, 100% precision, recall and F1 on its fixture labels, and zero timeouts. Its p95 was 10.63 seconds and 259.02 MiB sampled memory. All four standard CI jobs passed on the measured revision, including the isolated Docker diagnostics and the 104-site compatibility suite across three viewports. Azure was left on its existing revision.

The follow-up root-cause change adds a specific Clerk bootstrap diagnostic and an offline validator for the disabled review record. The focused test suite passed 38 tests and verified that a matching POST still makes zero outbound requests. No additional live scans were run for that change.

[Raw before and after evidence](browser-session-live.json) · [Controlled raw results](browser-session-controlled.json) · [Docker benchmark and screenshots](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50273294047) · [CI](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50273289458)

[Test session and Clerk setup](../browser-session-scans.md) · [Azure verification, deployment and rollback](../deployment.md#azure-runshellscript-for-a-reviewed-dynamic-release) · [Earlier live and isolated Pages evidence](approved-live-followup.md)
