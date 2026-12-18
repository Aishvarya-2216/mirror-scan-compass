# MIRROR live compatibility and release gate

This comparison predates the exact dependency approvals. [Approved-origin live reruns and release gates](approved-live-followup.md)

**The 96% live release gate remains unmet.** The candidate completed 0 of 5 eligible live scans. One of 9 eligible pages returned HTTP 2xx, showed visible application content, and settled. All nine screenshots and axe audits completed. Authentication-required pages would be grouped explicitly. None were verified in this run, so none were removed from the eligible denominator.

## Authorized live before and after

The matched comparison used real Chromium and the production Compose scanner with its signed egress proxy on GitHub-hosted Linux. Both phases used the same five entries across four authorized HTTPS websites, a desktop viewport, a 12-second upper readiness window, four pages maximum and depth one. The dashboard was included as a separate authorized entry. Scans ran serially with a 15-second interval between requests. All external dependency approvals were empty.

The strict scan score requires complete route coverage, a settled HTTP 2xx document with visible content on every eligible route, a screenshot and a completed axe audit. HTTP errors, policy restrictions and unobserved graph routes stay in the denominator. The baseline scanner did not emit the new visible-content indicator.

| Live outcome | Baseline release source in Docker | Candidate scanner |
| --- | ---: | ---: |
| Scan reports returned | 5/5 | 5/5 |
| Complete eligible scans | 0/5 | 0/5 |
| Scanner-reported settled pages with HTTP 2xx | 1/9 | 1/9 |
| Strictly verified settled eligible pages | Unavailable | 1/9 |
| Scanner-reported settled pages, including rendered HTTP 404 fallbacks | 3/9 | 4/9 |
| Eligible page screenshots | 9/9 | 9/9 |
| Eligible page axe audits | 9/9 | 9/9 |
| Authentication-required entries | 0 | 0 |
| Policy-restricted scan entries | 5 | 4 |
| Policy-restricted page observations | 6 | 5 |
| Incomplete entries with route errors | 0 | 1 |
| API or browser readiness timeouts | 0 | 0 |
| Scan p95 duration | 24.28 s | 24.42 s |
| p95 sampled scanner-cgroup memory | 424.70 MiB | 421.88 MiB |

The p95 of five attempts is the maximum observed attempt. The comparison ran in disposable Linux Docker projects. Azure and the live GitHub Pages deployment were outside the deployment scope.

| Entry | Settled eligible pages | Measured blocker |
| --- | ---: | --- |
| MIRROR Public Demo | 1/4 | The deployed Pages routes `/results`, `/dashboard`, and `/scan/new` served the SPA through HTTP 404 fallbacks. The candidate completed all four observations with 41 outbound requests. The baseline stopped at 40 and refused a first-party font. The new static build produced and served HTTP 200 directory entries for all four client routes in Chromium. |
| ExpenseAI | 0/1 | The font stylesheet and the Clerk script origin were outside the authorized scope. The reported counter went from 11 legacy attempts to 4 candidate outbound requests. |
| SenTinal | 0/1 | Two font stylesheet requests and the Clerk script origin were outside the authorized scope. The reported counter went from 13 legacy attempts to 3 candidate outbound requests. |
| SplitSetGo homepage | 0/2 | Font and Clerk requests were blocked on both pages. The bounded media path fetched valid video samples, and the alternate video URLs `/hero-video.webm` and `/hero-video.mp4` served HTML. The 49,875,975-byte MP4 honored a 1 KiB range probe. The reported counter went from 30 legacy attempts to 20 candidate outbound requests. |
| SplitSetGo dashboard entry | 0/1 | The font stylesheet and Clerk script origin were outside the authorized scope. The reported counter went from 12 legacy attempts to 6 candidate outbound requests. |

The old counter included requests that policy refused before egress. The candidate counts those in a separate browser-attempt budget. The two counters use different definitions.

Dependency approval remains the next live validation gate. The baseline observed `https://fonts.googleapis.com` on ExpenseAI, SenTinal and SplitSetGo. The corresponding Clerk origins were `https://comic-snipe-29.clerk.accounts.dev`, `https://feasible-snipe-81.clerk.accounts.dev`, and `https://neutral-caiman-24.clerk.accounts.dev`. Any later font host or redirect destination requires its own exact approval. The browser stayed anonymous and no state-changing actions were taken.

[Raw live phases and scores](live-compatibility.json) · [Matched live baseline](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50206101448) · [Final live rerun](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50207306676)

## Controlled before and after

The original 150-scan suite retained 150 complete scans, 450 screenshots and 450 axe audits. Confirmed native and axe precision, recall and F1 stayed at 100% on the frozen labels. The candidate recorded zero timeouts, 10.51 seconds p95 scan duration and 258.21 MiB p95 sampled scanner memory. The corresponding baseline measurements were 10.57 seconds and 257.99 MiB.

The stored controlled baseline was measured at `ee479b6`. The backend and production Compose configuration at the deployed `2e9dd5b` revision match that measured source. The candidate was measured at `44f348a`. The controlled pass and the failed live gate are separate outcomes.

[Controlled comparison](compatibility-controlled.md) · [Raw controlled phases](compatibility-controlled.json) · [Candidate controlled Docker run](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50207342400)

## Verification scope

- The scanner checks visible startup and authentication markers, retains download and policy evidence, and takes a second passive DOM sample for confirmed control-level candidates. The sample has its own deadline within the existing scan work window.
- Per-scan approvals are tied to the last passive registration in the rescan UI. Prior approved origins stay visible when a response discovers another dependency. The next scan requires explicit approval again. Requests and bytes are capped separately from denied browser attempts. The dynamic API accepts bounded `request_limit` and `response_byte_limit` settings, and the UI offers adaptive, compact and extended profiles.
- A single media transfer can occupy an outbound connection at a time per page. Bounded range responses must use a supported media type and matching HTTP 206 byte offsets. Invalid sources have a separate attempt limit. Public static assets can be reused within a batch when their HTTP cache directives and scope permit it.
- Private Docker CI verified metadata refusal, signed proxy scope checks, browser closure after a renderer stall, continuation, and the 320-pixel route view. Browser closure succeeded in all 150 controlled candidate scans. [Candidate CI](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50207306586)
- Eight held-out checks passed locally, including six Chromium cases. They exercised a real bounded media response following a bad alternate source, a persistent splash, delayed hydration, an authentication gate, an intentional modal, and an unnamed control after timed revalidation. The two network checks exercised scope-first request accounting and exact media range validation.
- The first controlled candidate rerun exposed an HTTP 500 on the unnamed-button profiles. The follow-up check had requested an unregistered timing stage. The fix uses a bounded optional timing scope, and the held-out browser test now supplies the real scan timing budget. [First controlled candidate rerun](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50206111572)

The consolidation command
`python3 deploy/benchmark/score_live.py --baseline BASELINE.json --candidate CANDIDATE.json --enforce`
writes the raw phases, separate scan dispositions and verified gate outcomes. It exits with failure when either live 96% threshold is missed.

[Azure RunShellScript commands](../deployment.md#azure-runshellscript-for-a-reviewed-dynamic-release)
