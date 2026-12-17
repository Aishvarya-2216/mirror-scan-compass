# MIRROR platform upgrade

Baseline deployment `006549eb63192b67889d61ecb04f11e563a96297`. The branch uses a single
private scanner slot, controlled fixtures and an exact-origin network policy.

| Phase | Implementation | Validation |
| --- | --- | --- |
| 1 · Rendering | Adaptive capture, per-run windows up to 30 seconds, elapsed and timeout evidence, safe dependency suggestions for explicit review, and bounded demo capture. | 36 controlled tests passed, including redirect, stalled parser and delayed hydration. |
| 2 · Exploration | Existing BFS and six reviewed-fixture personas form the baseline. | Pending. |
| 3 · Detection | Existing fourteen detectors form the baseline. | Pending. |
| 4 · Verification | Existing structured exports and buggy/fixed replay form the baseline. | Pending. |
| 5 · Production hardening | Existing private gateway, rollback, and registry volume remain the deployment baseline. | Pending. |

Public inspection is passive. Session APIs, credentials and WebSockets are outside the
supported release scope pending a separately reviewed design. Rendering uses browser signals
common to ordinary websites. Project-specific selectors, rules or origin exceptions do
not belong in the scanner. ExpenseAI, SenTinal and other real websites require their own
authorized validation, separate from fixture benchmark results.
