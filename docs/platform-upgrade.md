# MIRROR platform upgrade

Baseline deployment `006549eb63192b67889d61ecb04f11e563a96297`. The branch uses a single
private scanner slot, controlled fixtures and an exact-origin network policy.

| Phase | Implementation | Validation |
| --- | --- | --- |
| 1 · Rendering | Adaptive capture, per-run windows up to 30 seconds, elapsed and timeout evidence, safe dependency suggestions for explicit review, and bounded demo capture. | 36 controlled tests passed, including redirect, stalled parser and delayed hydration. |
| 2 · Exploration | Verified BFS limits, pause between pages or actions, reviewed offline staging states, and role-based fixture controls. | 19 exploration, persona, registry and deployment tests passed. |
| 3 · Detection | Fourteen detectors, isolated automated accessibility checks, tablet emulation, performance timings and screenshot references. | 60 accessibility, dependency, deployment and detector tests passed. |
| 4 · Verification | Fresh-context checks for supported entry-page signals, explicit repeat status, repeat-gated structured exports, and downloadable regression JSON. | 50 tests passed, including a recurring exception and a transient exception. |
| 5 · Production hardening | Existing private gateway, rollback, and registry volume remain the deployment baseline. | Pending. |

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
