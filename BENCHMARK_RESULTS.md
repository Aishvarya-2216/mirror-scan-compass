# MIRROR Benchmark Results

All results are directly extracted from downloaded GitHub Actions artifacts (runs `51264910799` and `51270275916`). No thresholds were lowered and no websites were excluded.

## 1. Authorized Live Compatibility Cohort (10 attempts, 18 eligible pages)

| Metric | Run #15 (`e961057`) | Run #16 (`016ad98`) | Gate Requirement | Status |
| --- | ---: | ---: | ---: | --- |
| `eligible_complete_scans` | 2/10 (20.0%) | 2/10 (20.0%) | >= 96% | **FAIL** |
| `eligible_content_verified_pages` | 8/18 (44.4%) | 8/18 (44.4%) | >= 96% | **FAIL** |
| `eligible_page_screenshots` | 18/18 (100.0%) | 18/18 (100.0%) | >= 99% | **PASS** |
| `eligible_page_accessibility` | 18/18 (100.0%) | 18/18 (100.0%) | >= 99% | **PASS** |
| `p95_duration_ms` | 21,060 ms | **12,932 ms** | < 20,000 ms | **PASS** |
| `page/operation/api timeouts` | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | **PASS** |
| `scanner_execution_complete` | 10/10 (100%) | 10/10 (100%) | — | PASS |
| `transport_failure` observations | 2 | **0** | — | Improved |

### Per-Website Root-Cause Matrix (Run #16)

| Website | Rep 1 & 2 Status | Settled/Visited | Duration (Rep 1 / 2) | Exact Root Cause |
| --- | --- | --- | --- | --- |
| `aishvarya-2216.github.io/mirror-scan-compass/` | `complete` | 4/4 | 12,932 ms / — | Healthy within scope (was 21,060 ms in Run #15) |
| `expense-ai-zy2n.vercel.app/` | `policy_restricted` | 0/1 | 2,791 ms / 2,686 ms | Clerk `POST comic-snipe-29.clerk.accounts.dev/v1/dev_browser` refused in passive mode; stuck on loader |
| `sen-tinal-malware-detection-app.vercel.app/` | `policy_restricted` | 0/1 | 9,075 ms / 8,565 ms | Clerk `POST feasible-snipe-81.clerk.accounts.dev/v1/dev_browser` refused in passive mode; splash waited until settled at loader |
| `splitsetgo.vercel.app/` | `policy_restricted` | 0/2 | 4,652 ms / 4,308 ms | Clerk `POST neutral-caiman-24.clerk.accounts.dev/v1/dev_browser` refused; `/hero-video.webm` & `.mp4` return `text/html` (`target_defect`); `/hero.mp4` hit `scanner_limit` |
| `splitsetgo.vercel.app/dashboard` | `policy_restricted` | 0/1 | 2,343 ms / 2,350 ms | Clerk `POST /v1/dev_browser` refused; dashboard unpainted (`fcp=None`, `vis=False`) |

## 2. Controlled 150-Scan Production Compose Suite

| Metric | Run #15 (`e961057`) | Run #16 (`016ad98`) | Run #17 (`d34c154`) |
| --- | ---: | ---: | --- |
| Complete scans | 150/150 (100%) | 135/150 (90% — 15 `*-slow-parser` null-body bug, fixed in `d34c154`) | **150/150 (100%)** |
| Timeouts | 0 | 0 | **0** |
| `p95_ms` | 10,574 ms | **6,486 ms** | **7,373 ms** (-30.3% vs #15) |
| `median_ms` | 9,905 ms | 6,132 ms | **6,070 ms** (-38.7% vs #15) |

## 3. Public-Practice Cohort (72 attempts, 18 hosts, desktop + mobile)

| Metric | Run #15 (`e961057`) | Run #16 (`016ad98`) | Run #17 (`d34c154`) |
| --- | ---: | ---: | ---: |
| Complete scans | 4/72 | 4/72 | 4/72 |
| `p95_duration_ms` | 20,250 ms | **12,708 ms** | **16,943 ms** (-16.3% vs #15) |
| `page_timeouts` / `operation_timeouts` | 8 / 8 | 4 / 4 | **3 / 3** (all `www.automationtesting.co.uk/index.html` child route) |
| `practice.expandtesting.com` timeouts / dur | 4 / 12.7s | — | **0 / 3.9–4.9s** |
| `ecommerce-playground.lambdatest.io` timeouts / dur | 4 / 13.6s | — | **0 / 4.1–4.7s** |
| `books.toscrape.com` dur | 14.2–14.6s | 8.4–8.6s | **8.7–8.9s** |
| `automationexercise.com/products` timeouts | 0 | 4 (empty HTTP 403) | **0** (4.2–5.6s) |

## 4. Authorized Live Run #17 (`d34c154`, run `51273597845`)

- `eligible_complete_scans`: **2/10 (20.0%)** (8/10 blocked by Clerk `POST /v1/dev_browser` or transient `render_readiness` error on `splitsetgo.vercel.app/` rep 1 at 565 ms)
- `eligible_content_verified_pages`: **8/17 (47.1%)**
- `eligible_page_screenshots` / `eligible_page_accessibility`: **16/17 (94.1%)** (rep 1 SplitSetGo 502; rep 2 SplitSetGo 200)
- `p95_duration_ms`: **15,338 ms** (**PASS** `< 20,000 ms`)
- `page/operation/api timeouts`: **0 / 0 / 0** (**PASS**)
- `transport_failure` observations: **0** (down from 2 in Run #15)

## Historical Reports

- [docs/benchmarks/browser-session-live.md](docs/benchmarks/browser-session-live.md)
- [docs/benchmarks/public-practice.md](docs/benchmarks/public-practice.md)
- [docs/benchmarks/live-compatibility.md](docs/benchmarks/live-compatibility.md)
- [docs/benchmarks/approved-live-followup.md](docs/benchmarks/approved-live-followup.md)
