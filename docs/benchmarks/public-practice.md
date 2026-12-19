# Public practice release evidence

**The public release gate failed.** The scanner ran all 72 planned attempts on 18 operator-authorized hosts. Each host ran twice on desktop and twice on mobile. The measured scanner revision was `2244b5b3d3f84d391782a2b545fa757beafce460`.

The baseline used Chromium in production Compose with the signed egress proxy. Scans were passive and serial within each shard, with at least 15 seconds between scans. The exact entry URLs, operator permission sources, and authorized page depths are in the manifest. The run used no accounts or additional dependency approvals.

| Measure | All public attempts | Desktop | Mobile |
| --- | ---: | ---: | ---: |
| Strictly complete scans | 4/72 | 2/36 | 2/36 |
| Scanner execution complete under the existing score | 16/72 | 8/36 | 8/36 |
| Fully settled eligible pages | 8/1512 | 4/756 | 4/756 |
| Screenshot coverage among known eligible pages | 92/1512 | 46/756 | 46/756 |
| Accessibility coverage among known eligible pages | 92/1512 | 46/756 | 46/756 |
| p95 latency | 14.96 s | 15.06 s | 14.96 s |

All 92 visited pages produced a screenshot and a completed axe audit. Eight visited pages met the existing settled-content gate. The strict score keeps 1,420 known unobserved routes or requested-entry failures in the denominator, including links observed during entry-only scans whose scope did not allow following those links. Of 72 attempts, 56 were policy restricted, eight were incomplete and four failed before rendering. Recorded resource observations include 204 origin approval refusals, 90 non-passive method refusals and 32 scanner limits. The counts are observations and can overlap within one attempt. Eight page readiness timeouts corresponded to eight timed-out operations. The API returned zero timeouts. Scanner-cgroup p95 memory was 340.01 MiB.

Among 88 visited HTTP 2xx pages, 84 had a visible-content signal and eight also met the strict settled-content gate. The four LambdaTest ecommerce attempts timed out with no visible application content and missing stylesheet approvals. The four Expand Testing attempts timed out with visible content while Socket.IO GET requests stalled and POSTs were refused. Applitools returned HTTP 429 on all four attempts. These observations preserve the difference between visible content, readiness, and the accessibility of the target.

The independent HTTP checks covered 18 entry documents and four image resources. The two intentionally broken images each produced four matched positives. The audited URL-level precision, recall and F1 were each 100%, with 8 true positives, 76 observed true negatives and four unobserved negatives. This is a narrow document/resource audit. The first scoring pass incorrectly treated subresource errors as document errors on 12 attempts. The corrected scorer checks explicit document evidence and retains genuine resource errors separately. The strict readiness denominators remained unchanged.

## Per-host result

| Host | Practice category | Strictly complete | Outcomes |
| --- | --- | ---: | --- |
| books.toscrape.com | Static multi-page catalog | 0/4 | 4 policy restricted |
| quotes.toscrape.com | JavaScript-rendered content | 0/4 | 4 policy restricted |
| practice.expandtesting.com | Dynamic content | 0/4 | 4 policy restricted |
| automationexercise.com | Image-heavy product gallery | 0/4 | 4 incomplete |
| the-internet.herokuapp.com | Static page with intentionally broken image resources | 0/4 | 4 policy restricted |
| uitestingplayground.com | Animation practice | 0/4 | 4 failed |
| testpages.eviltester.com | Documentation for a responsive CSS test exercise | 0/4 | 4 policy restricted |
| example.cypress.io | Multi-page automation documentation | 0/4 | 4 incomplete |
| kitchen.applitools.com | Component demo directory | 0/4 | 4 policy restricted |
| www.automationtesting.co.uk | Multi-page test practice site | 0/4 | 4 policy restricted |
| demo.playwright.dev | React single-page application | 4/4 | 4 complete |
| ecommerce-playground.lambdatest.io | Media-heavy ecommerce demo | 0/4 | 4 policy restricted |
| www.globalsqa.com | AngularJS single-page search | 0/4 | 4 policy restricted |
| www.qa-practice.com | Multi-page form practice | 0/4 | 4 policy restricted |
| www.selenium.dev | Static HTML and Bootstrap form | 0/4 | 4 policy restricted |
| selectorshub.com | DOM and shadow DOM practice | 0/4 | 4 policy restricted |
| play1.automationcamp.ir | Interactive test practice | 0/4 | 4 policy restricted |
| automationintesting.online | Next.js booking demo | 0/4 | 4 policy restricted |

The cohort included verified React, Next.js and AngularJS deployments. Ecommerce galleries exercised image-heavy pages. A Vue deployment and a video-streaming fixture with clear operator permission were not available.

## Follow-up

Four animation-page attempts failed in document fetch before Chromium received a page. DNS, browser setup and cleanup succeeded. The scanner now records a sanitized transport category and allows one budgeted retry for an interrupted anonymous document response. It retains the DNS pin, signed proxy and original deadline. Proxy refusals and HTTP 429s stay outside the retry path.

The focused run used revision `fbb3248` and kept the same authorized URL and both viewports. HTTP 200 reports changed from 0/4 to 0/4. Strict completion changed from 0/4 to 0/4.

Connection setup failed before an HTTP response in all four attempts. No response retry was taken for those failures. Browser cleanup succeeded every time. The evidence does not distinguish scanner-to-proxy TCP setup from TLS inside the tunnel, so it cannot attribute the connection failure to the target or the runner. Automated regression tests cover safe recovery from an interrupted response, denial of a proxy refusal, and preservation of HTTP 429.

[Focused transport diagnostic](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50426634288)

## Historical compatibility and controlled suite

The earlier Clerk-dependent comparison remains at 0/10 strict scans and 2/28 settled eligible pages. The combined historical and new cohort counts are 4/82 strict scans and 10/1540 settled pages. The combined counts describe recorded evidence across different profiles and revisions. The public study does not supersede the earlier compatibility report.

The frozen controlled benchmark passed 150/150, with 450 screenshots, 450 axe audits, zero timeouts and 100% fixture precision, recall and F1. Its p95 was 11.06 seconds. All four standard CI jobs passed on the baseline benchmark revision.

[Authorization manifest](../../deploy/benchmark/authorized-public-practice.json) · [Raw scores and attempts](public-practice.json) · [Public and controlled artifacts](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50278563874) · [Benchmark revision CI](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50278555050) · [Clerk-dependent compatibility](browser-session-live.md)
