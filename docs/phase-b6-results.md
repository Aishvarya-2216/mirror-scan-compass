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

## Status / blockers
- The public-practice and controlled benchmarks, plus cgroup memory measurement, require GitHub Actions Linux Docker runners, which are not available in this Windows sandbox. Measured P95 memory/latency cannot be produced locally without fabricating results (prohibited).
- Honest assessment: targets (public P95 memory <300 MiB, latency <10s) remain UNVERIFIED here. The memory regression test and CI profiling are the vehicle for measurement. No scanner backend logic was changed without a measurable reason.