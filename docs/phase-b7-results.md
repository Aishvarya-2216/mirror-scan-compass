# Phase B7 — Real-World Website Compatibility and Coverage Results

## Baseline (Benchmark #43)
- Controlled benchmark: 10/10 shards passed
- Public benchmark: 64/72 HTTP 200 responses
- Public P95 latency: 9,976 ms (PASS <10s)
- Public P95 memory: 442.5 MiB (deferred)
- CI and security: PASS
- Clerk-dependent websites: deferred by owner

## Implemented (source change)
- `backend/app/network.py`: added `classify_http_status(status)` helper that classifies 401/403/407/429 as `target_access_restricted` and 5xx as `target_defect` — distinguishing genuine target-side failures (bot protection, authentication, server defects) from scanner defects. Used at the resource-failure call site.
- Regression test in `tests/test_benchmark14_fixes.py`: parametrized coverage of 403/401/429 → target_access_restricted and 502/503/504/404 → target_defect.

## Acceptance status (not yet measured end-to-end)
The full production acceptance gate (eligible non-Clerk complete scans >=99%, content verification >=95%, screenshot/accessibility 100%, detector precision/recall/F1 >=99%, 150/150 controlled, zero scanner timeouts) requires GitHub Actions Linux Docker benchmarks that are not available in this Windows sandbox. Those targets remain UNVERIFIED here; no results were fabricated.

Clerk-dependent targets are reported separately as deferred, never counted as successful scans.