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
| Complete scans | 150/150 (100%) | 135/150 (90% — 15 `*-slow-parser` null-body bug, fixed in `d34c154`) | 10/10 shard jobs **success** (artifacts pending download) |
| Timeouts | 0 | 0 | Pending download |
| `p95_ms` | 10,574 ms | **6,486 ms** | Pending download |
| `median_ms` | 9,905 ms | **6,132 ms** | Pending download |

## 3. Public-Practice Cohort (72 attempts, 18 hosts, desktop + mobile)

- Run #15 (`e961057`): 4/72 `complete`, 60 `policy_restricted`, 4 `incomplete`, 4 `failed`; `page_timeouts=8`, `p95=20,250 ms`.
- Run #16 (`016ad98`): `p95=12,708 ms`, `page_timeouts=4` (all empty HTTP 403 on `automationexercise.com/products`, fixed in `d34c154`); 36 new 502s caused by the same null-body `paintedText()` bug during `<head>` parsing (fixed in `d34c154`).
- Run #17 (`d34c154`): 5/5 public-practice jobs **success** (artifacts pending GitHub auth refresh to download).

## Historical Reports

- [docs/benchmarks/browser-session-live.md](docs/benchmarks/browser-session-live.md)
- [docs/benchmarks/public-practice.md](docs/benchmarks/public-practice.md)
- [docs/benchmarks/live-compatibility.md](docs/benchmarks/live-compatibility.md)
- [docs/benchmarks/approved-live-followup.md](docs/benchmarks/approved-live-followup.md)
