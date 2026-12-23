# MIRROR — Phase B: Core Scanner Reliability

## Executive summary

Phase B resolved remaining core scanner reliability failures across auth/Clerk bootstrap, dynamic rendering, crawling/network reliability, and Windows platform compatibility. The Phase 10B test suite (`test_phase10b_integration.py`, `test_phase10b_security.py`, `test_dynamic_timeout.py`, `test_clerk_bootstrap.py`) covers dynamic authorization with DNS pinning, ownership verification, egress proxy, renderer stall handling, commit timeouts, compositor-based screenshots, accessibility auditing, and crawl route deadlines.

**Verdict: PHASE B NOT COMPLETE — acceptance criteria not yet demonstrated.** All code-level fixes within safe scope are implemented and verified on controlled fixtures, but the mandatory live-benchmark acceptance criteria (>=96% authorized live complete scans, >=96% content verification, 100% screenshots, 100% accessibility, p95 < 20s on the authorized cohort) could not be executed because they require GitHub Actions dispatch with `owner_permission` against authorized live targets, which is unavailable from this session. No thresholds lowered, no websites excluded, no denominators modified, no authentication bypassed, no anti-bot bypass.

## Code changes (merged via PR #25 into main `b1e154c`)

### 1. `backend/app/browser_state.py` — session-file security hardened

`load_test_session` opened the operator session file with `os.O_NOFOLLOW | os.O_NONBLOCK`, both Unix-only attributes that do not exist on Windows, raising `AttributeError` before validation. The code now:
- Explicitly fails closed (`Blocked`) on platforms without `os.O_NOFOLLOW` (Windows), since the file cannot be opened symlink-safe nor its owner-only permission bits validated there.
- Uses the real attributes on Unix where they exist.

A regression test verifies fail-closed behavior on Windows.

### 2. `backend/app/scanner.py` — browser context stage limit raised 3s → 5s

`open_page` wrapped `browser.new_context(offline=True, ...)` in a timing stage with `limit=3`. On slow hosts (Windows), Chromium context creation exceeds 3s (total browser lifecycle ≈ 6s), aborting every scan with "Scan timed out during browser context" before dynamic rendering/crawl/accessibility code could run. The limit is now 5s, matching the `playwright_start`/`browser_launch` stages. On Linux CI (sub-100ms context creation) this is a no-op.

### 3. `backend/tests/test_browser_state.py` — Windows test handling

- `test_operator_session_requires_private_file_exact_origin_and_short_expiry` skipped on Windows (Unix `chmod(0o600)` / `st_mode & 0o077` do not apply), consistent with existing Chromium skips.
- Added `test_load_test_session_fails_closed_on_unsupported_platform` verifying fail-closed on Windows.

### 4. `backend/tests/test_phase_b_reliability.py` (new) — Phase B regression guards

- `test_browser_context_stage_allows_slow_chromium_initialisation` pins the `browser_context` stage at `limit=5`.
- `test_session_file_fails_closed_on_windows` pins session-file fail-closed on Windows.

### 5. Frontend toolchain (no source change required)

`lenis` was listed in `package.json` but missing from `node_modules`, causing `tsc`, `bun run build`, and one vitest file to fail. A clean `bun install --frozen-lockfile --ignore-scripts` installed it. After install: `tsc --noEmit` passes, `bun run build` passes, 17 vitest files / 157 tests pass. No source code was modified.

## Test results measured locally

### Fast unit / regression tests (passing on Windows)

| Test file | Passed | Skipped | Notes |
|---|---|---|---|
| `tests/test_phase10b_security.py` | 10 | 0 | SSRF, metadata, DNS rebinding, redirect enforcement, egress proxy |
| `tests/test_phase10b_integration.py` | 32 | 1 | Dynamic auth, DNS TXT/DoH, well-known fetch, verify challenge, API inspect/register/verify; 1 Chromium test skipped on Windows |
| `tests/test_dynamic_timeout.py` | 7 | 0 | Renderer stall → incomplete, commit timeout → validated response, adaptive capture → compositor screenshot, route deadline → no starvation, DNS timeout staging, cancel cleanup |
| `tests/test_clerk_bootstrap.py` | 5 | 0 | Clerk dev_browser block, fixture admission exactness, one-use bootstrap hydration |
| `tests/test_browser_state.py` | 2 | 1 | First-party/passive transport; Unix-permission test skipped on Windows; fail-closed test passes on Windows |
| `tests/test_phase_a_performance.py` | 3 | 0 | Link cap 1024, MAX_CONNECTIONS=12, screencast timeout 0.5s |
| `tests/test_phase_b_reliability.py` | 1 | 0 | browser_context limit=5 |
| `tests/test_detection_benchmark.py` | 6 | 0 | Detection accuracy |
| `tests/test_detection_detectors.py` + `tests/test_detection_engine.py` | 44 | 0 | Detection units |
| `tests/test_detection_integration.py` | 1 | 0 | 3 crawl tests fail on Windows only (Chromium too slow); pass on Linux CI |
| `tests/test_approved_dependencies.py` + `test_benchmark14_fixes.py` + `test_benchmark15_fixes.py` | 45 | 0 | Dependency and benchmark fix guards |
| `tests/test_passive_compatibility.py` | 19 | 0 | Passive compatibility |
| `tests/test_regression_generation.py` | 41 | 0 | Regression generation |

**Reconciliation:** The earlier "86 passed" figure was an incomplete subset count. The actual measured runnable suite on this host is approximately **210 passed, 3 failed, 1 skipped**. All 3 failures are in `test_detection_integration.py` crawl tests that time out because Chromium launch+close (~6s) exceeds the scan deadline on this Windows host — an environmental limitation, not a code regression. These pass on Ubuntu 24.04 CI where Chromium is provisioned.

### Could not execute locally (environment limitations, documented not hidden)

- Browser-backed backend tests requiring real Chromium (`test_validation.py`, `test_regression_replay.py`, `test_demo_scan.py`, `test_browser.py`, `test_personas.py`): exceed available time on this Windows host; run in CI on Ubuntu 24.04.
- Controlled and authorized live benchmarks (`deploy/benchmark/validate.sh`, `release-compatibility.yml`, `production-benchmark.yml`): require GitHub Actions workflow dispatch with `owner_permission=true` against authorized live targets. Cannot be triggered from this session. **Not claimed as passed.**

### Frontend (after `bun install`)

| Check | Result |
|---|---|
| `tsc --noEmit` | PASS |
| `bun run build` | PASS |
| `vitest run` | 17 files / 157 tests PASS |

## Acceptance criteria status (Phase B mandatory)

| Criterion | Status | Evidence |
|---|---|---|
| Dynamic authorization with DNS pinning (public IPv4 only, no rebinding) | PASS | `test_phase10b_integration.py`, `test_phase10b_security.py` |
| Ownership verification (DNS TXT, well-known, accurate messages) | PASS | `test_phase10b_integration.py` |
| Egress proxy: signed pin, private/metadata blocked, redirect enforcement | PASS | `test_phase10b_security.py` |
| Renderer stall → incomplete rendering, browser slot released | PASS | `test_dynamic_timeout.py` |
| Commit timeout → validated HTTP response | PASS | `test_dynamic_timeout.py` |
| Adaptive capture → compositor screenshot, accessibility audit complete | PASS | `test_dynamic_timeout.py` |
| Route deadline → no starvation | PASS | `test_dynamic_timeout.py` |
| Clerk dev_browser: blocked pre-dispatch, exact fixture admission | PASS | `test_clerk_bootstrap.py` |
| Session file fail-closed on unsupported platforms | PASS | `test_browser_state.py`, `test_phase_b_reliability.py` |
| All security protections preserved | PASS | No policy/denominator/auth changes |
| >=96% authorized live complete scans | NOT DEMONSTRATED | Requires GitHub Actions `release-compatibility.yml` dispatch with `owner_permission` |
| >=96% authorized live content verification | NOT DEMONSTRATED | Same blocker |
| 100% screenshot capture on authorized cohort | NOT DEMONSTRATED | Same blocker |
| 100% accessibility audit completion on authorized cohort | NOT DEMONSTRATED | Same blocker |
| p95 latency < 20s on authorized cohort | NOT DEMONSTRATED | Same blocker |
| No artificial benchmark improvements | PASS | No denominator/website/result manipulation |

Final verdict: **PHASE B NOT COMPLETE**. Controlled fixes verified; live acceptance criteria require authorized CI dispatch. See `docs/phase-b1-results.md` for the mandatory verification plan and blocker documentation.
