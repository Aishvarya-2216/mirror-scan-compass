# MIRROR Known Limitations

1. **Clerk Development Session Initialization (`POST /v1/dev_browser`)**:
   - Anonymous passive scans strictly block `POST` requests. ExpenseAI, SenTinal, and SplitSetGo require `POST /v1/dev_browser` on their `.clerk.accounts.dev` origins to finish client-side Clerk initialization.
   - MIRROR implements an opt-in, single-use, mode-`0600` bootstrap mechanism (`clerk_bootstrap.py`) for ownership-verified `authenticated` scans against isolated Development instances. Until an operator provisions those credentials and approves the isolated instances, those live sites remain `policy_restricted` in passive mode.
2. **Third-Party Dependency Origins in Passive Mode**:
   - Passive public-practice scans intentionally run with empty `approved_dependencies`. Third-party CDNs (`fonts.googleapis.com`, `cdnjs.cloudflare.com`, `cdn.jsdelivr.net`, `code.jquery.com`, etc.) are legitimately refused with `approval_required`.
3. **Target Website Defects & Anti-Bot Protections (Outside MIRROR)**:
   - `splitsetgo.vercel.app/hero-video.webm` and `/hero-video.mp4` return `text/html` instead of video MIME types.
   - `splitsetgo.vercel.app/dashboard` renders an unpainted black viewport (`fcp=None`) without a session.
   - `kitchen.applitools.com` invokes Vercel bot challenge (`POST /.well-known/vercel/security/request-challenge`). MIRROR never bypasses bot/CAPTCHA challenges.
   - `automationexercise.com/products` returned empty HTTP 403 in benchmark #16.
   - `uitestingplayground.com/animation` fails TCP connect before returning an HTTP response from GitHub Actions runners.
4. **WebSockets & Streaming Apps**:
   - Outbound WebSockets remain blocked (`block_socket`, close code 1008). Persistent polling transports (`socket.io`, SSE, long-poll) no longer stall readiness timeouts, but sites depending on live socket state remain `partial` / `policy_restricted`.
5. **Constrained Single-Worker Deployment**:
   - `Standard_B2als_v2` (4 GB RAM) runs 1 active browser scan at a time. Load testing at concurrency 1/5/10/25/50 has **not** been executed in this session.
6. **Local Environment Tooling**:
   - This Windows sandbox lacks `docker`, `semgrep`, `trivy`, `gitleaks`, `pip-audit`, `bandit`, and `lighthouse`. Full container, image, and Lighthouse audits must run in Linux CI or an authorized runner.
