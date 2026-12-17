# MIRROR platform upgrade

Baseline deployment `006549eb63192b67889d61ecb04f11e563a96297`. The branch uses a single
private scanner slot, controlled fixtures and an exact-origin network policy.

| Phase | Implementation | Validation |
| --- | --- | --- |
| 1 · Rendering | Adaptive capture, per-run windows up to 30 seconds, elapsed and timeout evidence, safe dependency suggestions for explicit review, and bounded demo capture. | 36 controlled tests passed, including redirect, stalled parser and delayed hydration. |
| 2 · Exploration | Consented public same-origin BFS, optional continuation, pause, reviewed offline staging states, and role-based fixture controls. | 19 exploration, persona, registry and deployment tests passed. |
| 3 · Detection | Fourteen detectors, isolated automated accessibility checks, tablet emulation, performance timings and screenshot references. | 60 accessibility, dependency, deployment and detector tests passed. See the benchmark for labelled accuracy. |
| 4 · Verification | Fresh-context checks for supported entry-page signals, explicit repeat status, repeat-gated structured exports, and downloadable regression JSON. | 50 tests passed, including a recurring exception and a transient exception. |
| 5 · Production hardening | URL-first passive inspection, retained summaries, report JSON, severity filters, and responsive graph. | Registry restart, retention, public continuation, redirect reporting and scoped browser checks passed. |

Verified staging plans are the only opt-in source of reviewed browser actions. Public inspection is passive. Session APIs, credentials and WebSockets are outside the
supported release scope pending a separately reviewed design. Rendering uses browser signals
common to ordinary websites. Project-specific selectors, rules or origin exceptions do
not belong in the scanner. ExpenseAI, SenTinal and other real websites require their own
authorized validation, separate from fixture benchmark results.

## Reviewed staging plans

An operator can place a small JSON array at `/approval/staging.json` in the
existing read-only approval mount. A plan selects an exact HTTPS origin and
encoded entry path, includes an ISO 8601 expiry, and lists up to 12 reviewed
actions. Each action includes the rendered role, exact accessible name, and
kind `activate` or `check_required`. Do not include credentials. The run
requires current ownership verification and explicit staging selection.
Before an action it closes pending transport and denies new browser requests.
It reports inconclusive actions and stops on repeated states. Only DOM-local
behaviour and browser validity checks are supported in staging.

## Public URL scans and evidence

Choose **Dynamic registration**, enter a public URL, confirm permission, and use
**Register and inspect** for a passive, multi-page check. The scanner discovers
same-origin document links and supported hash routes after rendering. Ownership
verification unlocks reviewed staging plans. Desktop, tablet, and mobile
inspection use fresh contexts for each route.
Blocked public dependency origins appear as suggestions. Add the needed origins
for review and confirm them before running a new scan. The initial scan never
contacts suggested origins.

The report distinguishes the load event, render observation window, coverage,
automated accessibility results, and repeat observations. History stores up to
100 completed scan summaries per owner for 30 days. It records the exact origin,
completion time, viewport, rendering status and counts. Page paths, titles,
query values, dependency lists, screenshots and regression code are excluded
from persistent history. The full report and test exports can contain private
website evidence and should be shared only with authorized reviewers.

Each batch visits up to eight routes at a depth up to three, under the existing
request, byte and time limits. The graph and coverage label distinguish scanned,
discovered, and blocked routes. In-memory continuation needs fresh consent and
the same site, viewport, checks and approved dependency origins. The latest
continuation expires after ten minutes of inactivity or a restart, with a cap
of six batches, 24 attempted routes and 320 discovered routes. The report
marks coverage partial when it exhausts limits, cannot inspect a route or
cannot settle its rendering. JS-only controls without a rendered URL are
outside passive route discovery. Ordinary section anchors are deduplicated.

Fresh-context verification covers supported findings on inspected routes
and shares each batch's request, byte and time limits. Asking for generated
tests gives the observer a longer minimum window for late JavaScript errors. Per-route viewport
captures and failed or blocked network requests are available from the graph.
The downloadable report JSON omits image bytes and continuation tokens. Large pages, cross-origin frames and accessibility rules requiring
human judgment have limited automated coverage. Performance evidence covers
browser timings under the inspection policy. Lighthouse, credentials, session
APIs, WebSockets and automated submissions are outside this release scope.

## Validation

See [the controlled benchmark](platform-benchmark.md) for reproduction commands,
measured outcomes and exclusions.

## Azure release and rollback

Use the existing private VM, named volume, and gateway. After review and merge,
follow the systemd and Tailscale steps in [deployment.md](deployment.md) and
run the reviewed release from the existing checkout:

```bash
cd /home/azureuser/mirror-scan-compass
git fetch origin main
git switch --detach <FULL_REVIEWED_MAIN_SHA>
bash deploy/release.sh "$(git rev-parse HEAD)" dynamic
bash deploy/stack.sh exec -T scanner python - < deploy/check_container.py
bash deploy/stack.sh exec -T scanner python - < deploy/check_dynamic.py
```

To return specifically to this branch's baseline, follow
[recovery.md](recovery.md) with
`006549eb63192b67889d61ecb04f11e563a96297` and mode `dynamic`. The old
version ignores the additive history table. Keep the existing `.env` and
`mirror_registry` volume. Confirm the private gateway and resolver checks before
reopening owner traffic.
