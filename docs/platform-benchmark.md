# MIRROR controlled compatibility benchmark

Use the same Chromium version as the scanner. The rendering benchmark creates
104 distinct loopback-only sites from 26 page patterns and four rendering
strategies. These cover markup and stylesheets, module startup, same-origin
data loading and delayed hydration. Each of desktop, tablet and mobile is a
separate configuration, giving 312 distinct site and viewport pairs. Four
repetitions give 1,248 browser executions. Each execution opens a fresh
isolated browser context, uses the scanner's request path and readiness
observer, and checks HTTP status, visible expected content and a viewport PNG.

```bash
cd backend
python -m pip install -r requirements.txt
python -m playwright install --with-deps --only-shell chromium
python -m validation.platform
python -m validation.accuracy
python -m validation.accuracy --extended-observation
MIRROR_TS_RUNNER_DIR=/absolute/path/to/playwright-runner python -m validation.repeat
```

Use Node with `@playwright/test@1.66.0` and the matching Chromium installation
for the repeat step. The CI workflow runs the labelled detection and controlled
site suites and logs the individual misses. Rendering exits with a failure
when the measured rate falls below 95%.

## Measured results

| Run | Distinct cases | Repetitions | Successful executions | Result |
| --- | ---: | ---: | ---: | ---: |
| Initial render pilot | 32 pages × 3 viewports | 11 | 1,005 / 1,056 | 95.17% |
| Expanded render pilot | 104 sites × 3 viewports | 1 | 286 / 312 | 91.67% |
| Dedicated GitHub CI | 104 sites × 3 viewports | 4 | 1,248 / 1,248 | 100% |
| Buggy/fixed replay in CI | 8 exported tests × 2 fixture trees | 3 | 48 / 48 expected outcomes | 100% observed, 0 flaky tests |

The pilots used 2.5-second readiness windows and ran alongside other browser
and build tests on a two-CPU worker. The initial pilot used the original eight
patterns and checked HTTP status, visible content and readiness. The expanded
pilot used all 26 patterns, each with its own origin, and also required a PNG.
The current reproducible benchmark uses the scanner's default 4.5-second
window and a dedicated CI job. The measured CI run completed the rendering
suite in 369.19 seconds with zero failed cases. Pilot results should be read
individually. [Compatibility job](https://github.com/Aishvarya-2216/mirror-scan-compass/actions/runs/50031655665/job/154230713212)

Expanded pilot failures, grouped by page pattern:

| Pattern | Failed cases |
| --- | --- |
| comparison | data on all three viewports, hydration on desktop, module on all three viewports, static on tablet |
| directory | module on mobile |
| documentation | data on desktop |
| feed | hydration on desktop, module on mobile |
| reading-list | data on desktop and tablet, hydration on mobile |
| recipe | data on desktop and tablet, module on tablet |
| settings-demo | data on all three viewports, module on desktop and tablet, static on tablet |
| web-component | module on mobile, static on tablet |

Before the adaptive evidence release, the labelled detection run covered 20 pages, including seven clean controls.
Across confirmed and suspected findings it recorded 13 true positives,
zero false positives and one false negative. Precision was 100% and recall
was 92.86%, below the 95% recall target on this sample. The missed case was
an asynchronous JavaScript exception that fired 2.5 seconds after load
(`async.html`). Confirmed findings alone had 11 true positives, zero false
positives and three false negatives. The three unsupported generated assertions
covered stuck loading, slow loading and focus styling. The extended run
uses the same bounded observation floor as the opt-in regression checks
and scores against the same labels. It recorded 14 true positives, zero
false positives and zero false negatives. Counting only confirmed findings
in the extended run leaves 12 true positives, zero false positives and two
false negatives. Both remaining observations were labelled suspected.

The replay sample used eight findings, eight executable tests, 24 expected
failures on buggy fixtures and 24 expected passes on corrected fixtures.
It establishes observed repeatability for that sample. It does not establish
a 99% reliability guarantee across external websites.

The compatibility sample exercises web platform behavior used by ordinary
sites. It does not certify specific frameworks, CMS products, or e-commerce
installations. It excludes Internet variability, external production accounts,
CAPTCHA, browser authentication flows and state-changing actions. Dependency
and redirect restrictions are covered by separate controlled integration tests.


## Adaptive evidence release

The standard labelled fixture run now uses the regular live readiness window.
Executable scripts allow a bounded startup observation. The extended run adds
a longer minimum even on other pages. The target labels are unchanged. A busy
finding is confirmed only for the finite period covered by consecutive browser
samples. A confirmed parser delay requires both browser milestones to cross the
document-readiness threshold. A loading indicator does not add time to a
completed navigation measurement.

Run both acceptance checks with the same Chromium used by the scanner.

```bash
cd backend
python -m validation.accuracy --enforce
python -m validation.accuracy --extended-observation --enforce
```

Each command checks 95% recall and 98% precision for all findings and again
for confirmed findings alone. The existing per-category evidence and fixture
exclusions still apply. Public live readiness remains a separate acceptance
check on exact authorized targets.


The local adaptive-evidence runs used the same 20 labelled pages and seven
clean controls. Each row represents 14 labelled positive observations.

| Profile | True positives | False positives | False negatives | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard, all findings | 14 | 0 | 0 | 100% | 100% |
| Standard, confirmed only | 14 | 0 | 0 | 100% | 100% |
| Extended, all findings | 14 | 0 | 0 | 100% | 100% |
| Extended, confirmed only | 14 | 0 | 0 | 100% | 100% |

The finite busy observation, browser-measured parser delay, and late JavaScript
exception account for the change in confirmed standard recall. These scores
apply to the labelled fixture set. They do not measure detection precision
or recall on public sites.
