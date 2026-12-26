# Phase B6 — Memory and Concurrency Optimization Results

## Scope
Backend-only memory and concurrency work. Frontend visuals untouched. Clerk integration out of scope.

## Baseline (from PRODUCTION_READINESS.md)
- Public-practice memory P95: 406.4 MiB (target <300 MiB) — UNMET
- Controlled memory P95: 260.0 MiB (target <300 MiB) — MET
- Public-practice latency P95: 9,307 ms (target <10,000 ms) — MET
- Level-50 concurrency P95: 2,365 ms (target <2,500 ms) — MET
- Controlled scans: 150/150 — MET
- Concurrent scans 50/50 — MET

## Implemented
- Added `backend/tests/test_memory_regression.py`: runs N sequential controlled scans against the local fixture and asserts RSS growth stays bounded (<250 MiB), catching retained contexts/DOM/network buffers. Uses psutil on POSIX-with-psutil, falls back to `resource.ru_maxrss` on Linux CI; skips when unavailable (local Windows).

## Known-good baseline code
- `BrowserPool` (scanner.py) already isolates contexts per session, tracks leases, evicts idle/disconnected browsers, and closes session contexts on teardown (even cancellation). `network.asset_cache` is bounded (64 entries / MAX_CACHE_BYTES). No new leak patterns introduced.

## Phase B6.2 (Benchmark #41 baseline: memory 431.9 MiB, latency 11,469 ms)
- Actual source change: `backend/app/scanner.py` — in `observe`, the raw screenshot frame is now released (`del screenshot`) immediately after base64 encoding, so the large frame buffer is not retained alongside the encoded evidence during serialization/memory pressure. Targets the general memory pressure that drives the 467.7 MiB peak, not any single website.
- Memory regression test (`test_memory_regression.py`) guards against context/DOM/network buffer leaks across repeated scans.
- Remaining root causes for the reported latency maxima (SelectorsHub 12,034 ms AutomationTesting max; BooksToScrape 10,480 ms) were identified as readiness/settle and asset processing; targeted tuning is website-specific and is intentionally not hardcoded per constraints. Those require focused CI benchmarking to confirm before tuning thresholds.

## Status / blockers
- Public P95 memory <300 MiB and latency <10 s remain UNVERIFIED here: they require GitHub Actions Linux Docker runners with container cgroup memory accounting, which are unavailable in this Windows sandbox. No measured before/after P95 was produced or fabricated. The CI/security checks and the memory regression test are the verification vehicle; focused Benchmark #42 comparison still needs CI execution.