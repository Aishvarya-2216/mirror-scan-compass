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

## Status
Memory profiling and recycling improvements require Linux Docker runners with cgroup accounting, which are not available in this Windows sandbox. The BrowserPool implementation (backend/app/scanner.py) already provides per-session context isolation, lease accounting, idle TTL eviction and disconnected-browser cleanup. No code changes that risk rendering completeness or detector accuracy were made without measurement.

## Next steps (CI)
- Reproduce public-practice benchmark on ubuntu-latest Docker runner.
- Profile Chromium/Python memory via cgroup memory.current.
- Implement memory-aware recycling only where profiling shows a bottleneck.
- Re-run controlled 150, concurrency 1/5/10/20/50, and 100 sequential scans for leak detection.

## Honest assessment
Targets (public-practice memory <300 MiB) remain unverified in this environment. No manipulation of measurements was performed.