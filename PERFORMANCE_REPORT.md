# MIRROR Performance Report

All numbers below are measured from actual GitHub Actions benchmark artifacts downloaded from runs `51264910799` (Run #15, commit `e961057`) and `51270275916` (Run #16, commit `016ad98`).

## Before vs After (Run #15 → Run #16)

| Cohort / Metric | Run #15 (`e961057`) | Run #16 (`016ad98`) | Target | Status |
| --- | ---: | ---: | ---: | --- |
| Authorized live `p95_duration_ms` | 21,060 ms | **12,932 ms** (-38.6%) | < 20,000 ms | **PASS** (<10s stretch not yet met) |
| Authorized live `p95_scanner_peak_bytes` | 488.4 MB | 583.1 MB | < 300 MiB | **FAIL** (multi-page crawl peak) |
| MIRROR demo rep 1 total duration | 21,060 ms | **12,932 ms** | < 20,000 ms | PASS |
| MIRROR demo rep 1 `render_readiness` | 13,243 ms | **6,877 ms** (-48.1%) | — | Improved |
| MIRROR demo rep 1 `detector_signals` | 3,025 ms | **2,504 ms** (-17.2%) | — | Improved |
| MIRROR demo rep 1 `accessibility` (axe) | 2,186 ms | **1,814 ms** (-17.0%) | — | Improved |
| Controlled 150-scan `p95_ms` | 10,574 ms | 6,486 ms | **7,373 ms** (-30.3% vs #15, **PASS** `<10s`) |
| Controlled 150-scan `median_ms` | 9,905 ms | 6,132 ms | **6,070 ms** (-38.7% vs #15) |
| Public practice (72 attempts) `p95_duration_ms` | 20,250 ms | 12,708 ms | **16,943 ms** (-16.3% vs #15, **PASS** `<20s`) |
| Authorized live `p95_duration_ms` | 21,060 ms | 12,932 ms | **15,338 ms** (-27.2% vs #15, **PASS** `<20s`) |

## What Drove the Latency Reduction

1. **Child-route readiness floor (`readiness.py`, `inspection.py`)**: Already-loaded child routes and HTTP >= 400 fallback documents skip the redundant 2.8s entry-route script observation floor while preserving the full floor on entry routes and regression observation. Reduced child routes on MIRROR demo from ~2.9s to ~1.08s each.
2. **Viewport-bounded `elementFromPoint()` (`detection/signals.py`)**: Restricts occlusion hit-testing to in-viewport elements (capped at 64 calls) to avoid forced synchronous layouts on large DOMs.
3. **Early exit on definitively blocked dependencies (`readiness.py`)**: Eliminates full 12s waits when Clerk initialization, unapproved critical stylesheets/scripts (zero content), or empty HTTP 401/403/407/429 responses block progress.

## Unmeasured / Pending

- **Concurrency load tests (1 / 5 / 10 / 25 / 50)** on owned controlled fixtures — not executed in this session (requires Linux Docker host).
- **Lighthouse desktop/mobile audits** — `lighthouse` CLI not installed locally.
