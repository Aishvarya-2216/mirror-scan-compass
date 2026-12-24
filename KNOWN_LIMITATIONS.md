# MIRROR Known Limitations

1. **Clerk Development Session Initialization (`POST /v1/dev_browser`)**:
   - Anonymous passive scans strictly block `POST` requests. ExpenseAI, SenTinal, and SplitSetGo require `POST /v1/dev_browser` on their `.clerk.accounts.dev` origins to finish client-side Clerk initialization.
   - MIRROR implements an opt-in, single-use, mode-`0600` bootstrap mechanism (`clerk_bootstrap.py`) for ownership-verified `authenticated` scans against isolated Development instances. Until an operator provisions those credentials and approves the isolated instances, those live sites remain `policy_restricted` in passive mode.
2. **Third-Party Dependency Origins in Passive Mode**:
   - The public-practice manifest now explicitly approves observed static/public origins for 12 entries (fonts, CDNs, jQuery, Bootstrap, Tailwind, the Optimizely logging origin, etc.) within the scanner's 5-origin cap. Entries without an allowlist still refuse third-party CDNs with `approval_required`; auth SDK/state-changing endpoints remain blocked.
3. **Target Website Defects & Anti-Bot Protections (Outside MIRROR)**:
   - `splitsetgo.vercel.app/hero-video.webm` and `/hero-video.mp4` return `text/html` instead of video MIME types.
   - `splitsetgo.vercel.app/dashboard` renders an unpainted black viewport (`fcp=None`) without a session.
   - `kitchen.applitools.com` invokes Vercel bot challenge (`POST /.well-known/vercel/security/request-challenge`). MIRROR never bypasses bot/CAPTCHA challenges.
   - `automationexercise.com/products` returns an empty HTTP 403; Phase B3 classifies this as a target access denial/incomplete rather than a scanner policy block.
   - `uitestingplayground.com/animation` fails TCP connect before returning an HTTP response from GitHub Actions runners.
4. **WebSockets & Streaming Apps**:
   - Outbound WebSockets remain blocked (`block_socket`, close code 1008). Persistent polling transports (`socket.io`, SSE, long-poll) no longer stall readiness timeouts, but sites depending on live socket state remain `partial` / `policy_restricted`.
5. **Constrained Single-Worker Deployment**:
   - `Standard_B2als_v2` (4 GB RAM) runs 1 active browser scan at a time. Load testing at concurrency 1/5/10/25/50 has **not** been executed in this session.
6. **Local Environment Tooling**:
   - This Windows sandbox lacks `docker`, `semgrep`, `trivy`, `gitleaks`, `pip-audit`, `bandit`, and `lighthouse`. Full container, image, and Lighthouse audits must run in Linux CI or an authorized runner.
7. **Configured Crawl Scope and Page Limits**:
   - `max_depth: 0` targets (for example `example.cypress.io/commands/querying`) intentionally do not follow links; the entry scan is complete only if the entry settles. `books.toscrape.com` and `www.automationtesting.co.uk` are page-limited (4 visited vs 104/21 discovered) and remain incomplete by configured scope, not because of dependency approvals.
8. **Non-Passive Methods and Persistent Realtime Transports**:
   - The scanner allows GET/HEAD for passive inspection. POST/XHR state-changing requests are refused (`non_passive_method`), and persistent WebSocket/SSE/long-poll activity is recorded but not waited on indefinitely. `practice.expandtesting.com/dynamic-content` and `kitchen.applitools.com` can remain partial/policy_restricted for these reasons; this is not an auth/CAPTCHA bypass.
9. **Cross-Site Navigations and Iframes**:
   - The scanner isolates origins and blocks unapproved cross-site document navigations/frames. `selectorshub.com` can remain policy_restricted for extra `selectorshub.info`/`docs.google.com` navigations even after its first-party/static dependencies are approved.
10. **Isolated Clerk Authenticated Scanning**:
   - Anonymous passive scans must continue blocking `POST /v1/dev_browser`. Authenticated scanning requires an ownership-verified site, an isolated Clerk Development frontend-API origin, a mode-0600 `<site_id>.clerk.json`, a mode-0600 test session, and `browser_mode: "authenticated"` plus `browser_session_confirmed: true` in the manifest/runner. These provisions were not present in this session; the live Clerk sites remain passive/policy_restricted until then.
11. **Memory Measurement and the 300 MiB Gate**:
   - `scanner_peak_bytes` reads cgroup `memory.current`, which includes page cache and all processes in the scanner cgroup, not just anonymous scanner memory. Run #19 measured 576.7 MB live / 357.8 MB public p95 against the <300 MiB target; no memory reduction or anonymous-memory measurement was verified yet. Treat the gate as unverified until #20 reports both cgroup current and anonymous memory.
12. **Public-Practice Gate and Benchmark #20**:
   - The public-practice workflow uploads shards but does not enforce the 96% public gate. The 18-target/4-attempt denominator is fixed; no targets or attempts were excluded. Phase B3 fixes the 403 classification and explicit dependency allowlists, but #20 has not run. Remaining failures may be target 502/403, configured page/depth limits, POST/realtime isolation, or Clerk provisioning; report them separately rather than changing denominators or lowering gates.
