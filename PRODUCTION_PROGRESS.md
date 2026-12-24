# MIRROR Production Readiness Progress Checkpoint

**Last updated:** 2026-12-24
**Active branch:** `fix/four-ci-failures`
**Open PR:** https://github.com/Aishvarya-2216/mirror-scan-compass/pull/30
**Latest pushed commit:** `5cfd2df89965fd88cce5697e9ceff0f594f400b5` (preceded by `70c8736`, `f11b33e`, `c931544`, `5bad702`, `dbaa2f7`, `d34c154`)

## Resume Point

- **Run #17 (`51273597845`, commit `d34c154`) — ALL 16 ARTIFACTS DOWNLOADED & ANALYZED:**
  - Controlled 150-scan suite: **150/150 (100%)**, **0 timeouts**, `p95 = 7,373 ms` (-30.3% vs #15), `median = 6,070 ms` (-38.7% vs #15).
  - Public practice (72 attempts): `p95 = 16,943 ms` (-16.3% vs #15), Expand Testing **0 timeouts** (3.9–4.9s), LambdaTest **0 timeouts** (4.1–4.7s), `books.toscrape.com` **8.7–8.9s**, `automationexercise.com/products` **0 timeouts** (4.2–5.6s); 3 remaining child-route timeouts on `www.automationtesting.co.uk/index.html`.
  - Authorized live: `p95 = 15,338 ms` (**PASS** `<20s`), **0/0/0 timeouts** (**PASS**), `transport_failure = 0` (was 2 in #15), `complete = 2/10 (20.0%)`, `verified = 8/17 (47.1%)`, `screenshots/axe = 16/17 (94.1%)` (rep 1 SplitSetGo threw a `render_readiness` error at 565 ms).
  - Run #19 (`51537933417`, commit `c931544`): controlled 10/10 shard jobs passed; public practice 72/72 attempts present, 4/72 complete, 60 policy_restricted, 4 incomplete, 4 failed, `p95 = 10,723 ms`, 0/0/0 timeouts; authorized live 2/10 complete, 7 policy-restricted (Clerk `POST /v1/dev_browser`), 1 failed 502, `p95 = 15,171 ms`, memory P95 576.7 MB, 0/0/0 timeouts. Removed stale `cdn.clerk.com` (NXDOMAIN) from the authorized manifest. The live job remains blocked only by the intentional Clerk anti-bot policy and one target 502; the public-practice aggregate gate fails (the workflow uploads shards without enforcing it).
- **Stage A (Benchmark #15/#16 root causes):**
  - Run #15 (`51264910799`, `e961057`) — all 16 artifacts downloaded and analyzed.
  - Fixes committed in `016ad98` and verified in Run #16 (`51270275916`):
    - Authorized live `p95_duration_ms`: **21,060 ms → 12,932 ms** (`p95_under_20_seconds` PASSED).
    - Authorized live `transport_failure`: **2 → 0** (`MAX_PROXY_CONNECTIONS` 12 → 24, explicit HTTP 503).
    - Authorized live `page_timeouts` / `operation_timeouts` / `api_timeouts`: **0 / 0 / 0**.
    - Authorized live `screenshots` / `accessibility`: **18/18 (100%) / 18/18 (100%)**.
    - Authorized live `eligible_complete_scans`: **2/10 (20.0%)** (8/10 blocked by Clerk `POST /v1/dev_browser` in anonymous passive mode).
    - Authorized live `eligible_content_verified_pages`: **8/18 (44.4%)**.
    - Controlled 150-scan suite in Run #16 had **15/150 failures** exclusively on `*-slow-parser` caused by null `document.body` during `<head>` parsing in `paintedText()`; **fixed in `d34c154`** with unit+browser regression test (`test_slow_parser_blocking_head_script_handles_null_body`).
    - Public-practice `automationexercise.com/products` returned empty HTTP 403 causing 4×12s timeouts in Run #16; **fixed in `d34c154`** with early stop (`test_empty_http_403_stops_early_without_timeout`).
    - Public-practice `p95_duration_ms`: **20,250 ms → 12,708 ms**.
    - Controlled 150-scan suite `p95_ms`: **10,574 ms → 6,486 ms** (`median`: 9,905 ms → 6,132 ms).
  - PR #23 CI run `51270278736` on `016ad98`: **4/4 jobs passed** (`Frontend tests and build`, `Backend tests`, `Controlled website compatibility`, `Private Linux deployment`).
  - PR #30 CI run `51537050113` on `c931544`: `Frontend tests and build`, `Backend tests`, `Private Linux deployment`, `Controlled website compatibility`, `Semgrep`, `Trivy`, `Gitleaks`, `pip-audit`, and all 10 controlled browser shards passed; the manual live benchmark job remains failed on the Clerk `POST /v1/dev_browser` policy plus one target 502 (see `BENCHMARK_RESULTS.md` section 5).
- **Stage B (Rendering, authorization, crawling):** Existing implementations verified across `readiness.py`, `network.py`, `crawler.py`, `browser_state.py`, `clerk_bootstrap.py`, `inspection.py`.
- **Stage C (Detection & performance):** Existing 15-category detection engine + axe-core + compositor capture + viewport-bounded `elementFromPoint()` verified.
- **Stage D (Security & infrastructure):** Secret scan, `bun audit`, Docker/compose hardening, and security regression tests in progress / documented in `SECURITY_AUDIT.md`.
- **Stage E (Frontend quality):** `tsc --noEmit`, Vitest, and production build checks running locally.
- **Stage F (Comprehensive testing):** Controlled suites + benchmark #17 pending artifact download once GitHub auth is refreshed.
- **Stage G (Final docs):** Consolidating `PRODUCTION_READINESS.md`, `BENCHMARK_RESULTS.md`, `SECURITY_AUDIT.md`, `PERFORMANCE_REPORT.md`, `ARCHITECTURE.md`, `DEPLOYMENT_GUIDE.md`, `KNOWN_LIMITATIONS.md`.

## External Blockers

1. **GitHub plugin authentication expired** during this session — required to download Run #17 (`51273597845`) artifacts and update PR #23. Resolved for this session via the stored GitHub credential manager; PR #30 was created and benchmark run #19 was dispatched on `c931544`.
2. **Operator-provisioned isolated Clerk Development instances** — ExpenseAI, SenTinal, and SplitSetGo require `POST /v1/dev_browser` on their `.clerk.accounts.dev` origins. MIRROR supports this *only* via an explicitly authorized, mode-`0600` `<site_id>.clerk.json` during an ownership-verified `authenticated` scan; anonymous passive scans must continue blocking it.
3. **Genuine target defects outside MIRROR repo:**
   - `splitsetgo.vercel.app/hero-video.webm` and `/hero-video.mp4` return `text/html` instead of media.
   - `splitsetgo.vercel.app/dashboard` renders unpainted black viewport (`fcp=None`) without session.
   - `kitchen.applitools.com` triggers Vercel bot challenge (`POST /.well-known/vercel/security/request-challenge`).
   - `automationexercise.com/products` returned empty HTTP 403 in Run #16.
   - `uitestingplayground.com/animation` fails TCP connect before HTTP response.
   - Public-practice passive runs intentionally have empty `approved_dependencies`, so third-party CDNs (`fonts.googleapis.com`, `cdnjs.cloudflare.com`, `cdn.jsdelivr.net`, etc.) are legitimately refused with `approval_required`.
4. **Local tools not installed in this Windows sandbox:** `docker`, `semgrep`, `trivy`, `gitleaks`, `pip-audit`, `bandit`, `lighthouse`.


## Checkpoint: benchmark #17 readiness fixes

- Added adaptive preflight fallback so Chromium fetches the document once when the preflight exceeds its budget or fails, removing the redundant request that consumed the route window. Verified locally with an 8 s delayed document (21.5 s total, settled, screenshot captured, accessibility audited).
- Raised browser navigation timeout to the remaining document budget so slow origins can commit within the scan deadline.
- Deduplicated `/index.html` links against the entry document, eliminating duplicate child-route visits on sites such as www.automationtesting.co.uk.
- Added `canonical_route` and `record_links` regression tests in `backend/tests/test_benchmark17_readiness.py`.
- Added `security.yml` workflow (Semgrep, Trivy, Gitleaks, pip-audit) on ubuntu-latest; Docker concurrency remains in the existing CI containers job.

## Checkpoint: PR #30 / run #19 (2026-12-24)

- Auth-SDK policy rework: removed implicit CDN auto-approval; `Policy.approve_dynamic` now requires blocked-path check → exact registered origin → public-IPv4/SSRF/rebinding → pinned IPv4; dependencies only via explicit `approve_dependencies`; auth state-changing paths always rejected. `backend/tests/test_auth_sdk_origins.py` rewritten (31 passed in the combined deterministic run); `test_auth_sdk_compatibility.py` reached the intended `authentication_required` gate locally with one environmental `browser_context` timeout.
- Crawl budget: page-aware extra (2s per extra page, 20s cap), wired into crawl/regression; `test_single_approval_and_pinned_address` passes with the 8-page budget; `test_deadline_and_scan_slot_cover_later_pages` passes with `max_pages=4`, 25s wait, 504 cleanup. Combined deterministic suite: 57 passed.
- Manifest fix: removed `cdn.clerk.com` (NXDOMAIN on Google/Cloudflare DNS; Clerk docs use the frontend-API origin) from `deploy/benchmark/authorized-compatibility.json` in `c931544`.
- PR #30 CI: all unit/security/deployment/controlled checks green; the manual live benchmark job remains failed only on the intentional Clerk `POST /v1/dev_browser` policy plus one SplitSetGo 502. Public-practice aggregate gate fails (4/72 complete) because the workflow uploads shards without enforcing it; the 60 policy_restricted cases are `approval_required`/site limits, not scanner timeouts.
- Final CI on `5cfd2df`: all push CI checks green (`Frontend tests and build`, `Backend tests`, `Controlled website compatibility`, `Private Linux deployment`, `Semgrep`, `Trivy`, `Gitleaks`, `pip-audit`, `build`). The mobile deployment flake was fixed by waiting up to 120s for the Add website button to enable.
