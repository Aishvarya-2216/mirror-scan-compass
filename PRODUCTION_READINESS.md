# MIRROR Production Readiness Verdict

**Verdict: FAIL (not yet production-ready for unauthenticated Clerk-dependent live sites).** Controlled 150-scan and CI suites are green; the remaining FAIL is the strict live cohort blocked by the intentional Clerk `POST /v1/dev_browser` policy plus one SplitSetGo 502. Phase B3 fixes are staged in PR #31 (target access-denial classification, explicit public dependency allowlists, authenticated live-mode wiring); #20 must still run before readiness can change.

**Latest complete baseline:** Run #19 (`c931544`) · PR #31 is merged. Runs #20 and #21 were cancelled; run #22 failed, with a Docker Hub 403 blocking one controlled shard and the live candidate still reporting access-policy/latency failures. No run after #19 is a complete replacement baseline.

The follow-up branch contains compatibility fixes, a lifespan-scoped Chromium process pool, and a real local-fixture concurrency workflow. The pool reuse regression and existing benchmark #15/#18 tests pass. Local Windows runs completed 1/1 and 5/5 scans, but the 5-way P95 was **10,968 ms** and cgroup memory was unavailable; no post-pool live or GitHub Actions benchmark has run. These results do not alter the readiness verdict or historical live baselines below.

## Acceptance Criteria Status

| Criterion | Target | Latest Verified Measurement | Status |
| --- | --- | --- | --- |
| Controlled browser test pass rate | 100% | Run #17 (`d34c154`): **150/150 (100%)**, 0 timeouts, `p95 = 7,373 ms`, `median = 6,070 ms`; Run #19: **10/10 controlled shard jobs passed** | **PASS** |
| Strict live scan completion | >= 96% (99% stretch) | Run #19 (`c931544`): **2/10 (20.0%)**; Run #17: 2/10 (20.0%) | **FAIL** (blocked by Clerk `POST /v1/dev_browser` + one SplitSetGo 502) |
| Eligible live content verification | >= 96% (95% coverage) | Run #19: **8/17 (47.1%)** (Run #17: 8/17, 47.1%; Run #16: 8/18, 44.4%) | **FAIL** (same Clerk blocker + SplitSetGo media/502) |
| Live screenshot coverage (visited) | 100% | Run #16: **18/18 (100%)**; Run #17/#19: **16/17 (94.1%)** (blocked SplitSetGo pages have no evidence) | **FAIL** |
| Live accessibility coverage (visited) | 100% | Run #16: **18/18 (100%)**; Run #17/#19: **16/17 (94.1%)** | **FAIL** |
| Avoidable render-readiness timeouts | 0 | Run #19 authorized live: **0 / 0 / 0**; public-practice: **0 / 0 / 0** (4 failures are 502s, not timeouts); `www.automationtesting.co.uk/index.html` child route: 3 in Run #17 | **PASS (live/public)** |
| Live P95 latency | < 20s (< 10s stretch) | Run #19: **15,171 ms**; Run #17: **15,338 ms** (controlled: **7,373 ms**) | **PASS (<20s)** / **FAIL (<10s live)** |
| Scanner memory P95 | < 300 MiB | Run #19 live: **576.7 MB** (Run #17: 609.0 MB; Run #16: 583.1 MB; controlled ~259 MiB) | **FAIL (multi-page live)** |
| Browser process reuse | Reuse Chromium across scans without sharing page state | Pool reuse/cleanup regression passes; local fixture p95: 4,468 ms at 1 scan and 10,968 ms at 5; memory unavailable | **IMPLEMENTED (5-way local p95 exceeds 10s target)** |
| TypeScript & production build errors | 0 | `tsc --noEmit`: **0**; `bun run build`: **0**; `mypy --platform linux`: **0** | **PASS** |
| Critical/high security vulnerabilities | 0 | Runtime code: 0 confirmed; `bun audit`: 1 high (`parse5` via `jsdom` devDep), 2 moderate (`semver` devDep); CI `semgrep`/`trivy`/`gitleaks`/`pip-audit` pass on ubuntu-latest | **PASS (CI)** / **PARTIAL (devDep advisories)** |
| Phase B3 classification & dependency fixes | Scanner/manifest explicitly classify 403/407/429 access denials and allowlist public deps | Code + tests green; #19 snapshot classified; #20 pending verification | FIXED (pending #20) |
| Lighthouse scores | >= 95 | Not executed (`lighthouse` CLI missing locally) | **UNVERIFIED** |
| Concurrency load test (1/5/10/20/50) | Real concurrent scans and saved measurements | Local Windows: 1/1 and 5/5 succeeded; p95 4,468/10,968 ms; 10/20/50 and Actions remain unrun | **PARTIAL (1 and 5 only)** |

## Summary Documents

- [PRODUCTION_PROGRESS.md](PRODUCTION_PROGRESS.md) — Resume checkpoint
- [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) — Before/after benchmark evidence
- [SECURITY_AUDIT.md](SECURITY_AUDIT.md) — Security tool results and open devDep findings
- [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) — Stage timing breakdown and latency improvements
- [ARCHITECTURE.md](ARCHITECTURE.md) — Runtime architecture and security boundaries
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) — Private Azure + Tailscale deployment & Clerk setup
- [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) — Explicit blockers and target defects

## Required Next Steps to Pass

1. Done: Run #17 (`51273597845`) artifacts were downloaded and the `d34c154` fixes verified (150/150 controlled); run #19 (`51537933417`, `c931544`) was dispatched after removing the stale `cdn.clerk.com` dependency, with measured results recorded in `BENCHMARK_RESULTS.md` section 5.
2. Provision isolated Clerk Development instances and mode-`0600` `<site_id>.clerk.json` authorizations for ExpenseAI, SenTinal, and SplitSetGo to test authenticated initialization end-to-end.
3. Resolve `parse5` (high) and `semver` (moderate) devDependency advisories and run `semgrep` / `trivy` / `gitleaks` / `pip-audit` + Lighthouse in Linux CI.

5. Dispatch the next production benchmark (controlled/public/live) and report raw metrics without changing denominators or lowering gates.
6. Verify scanner memory against <300 MiB using cgroup `memory.current` plus anonymous memory; reduce if above target.
7. Run Lighthouse and concurrency workflows in GitHub Actions; record actual concurrency levels 1/5/10/20/50 and Lighthouse scores.
8. Run benchmark #21 after the compatibility and browser-pool changes; compare against #19/#20 without changing cohort denominators or gates.
9. Track SplitSetGo target-side defects (`/hero-video.webm`, `/hero-video.mp4`, `/dashboard`) and `uitestingplayground.com/animation` 502 externally.

4. Fix target-side defects in SplitSetGo (`/hero-video.webm`, `/hero-video.mp4`, `/dashboard`) in its own repository.
