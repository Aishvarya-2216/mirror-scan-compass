# MIRROR Architecture

See also [docs/architecture.md](docs/architecture.md) and [docs/browser-session-scans.md](docs/browser-session-scans.md).

## Runtime Topology

MIRROR isolates untrusted browser execution from the private web UI, authentication gateway, and public internet:

1. **Private Gateway (`deploy/gateway.mjs`)**: Bound to `127.0.0.1:3400` (fronted privately via Tailscale Serve HTTPS; Funnel rejected). Enforces Basic Auth, `Host`/`Origin` validation, 16 KiB request body limit, and `X-Mirror-Gateway`.
2. **Web UI (`src/`, TanStack Start + React 19 + Nitro)**: Monochrome black/chrome/matte-grey workbench. Proxies validated API requests to FastAPI using `X-Mirror-Service-Token`.
3. **Scanner Service (`backend/app/`, FastAPI + Playwright Chromium)**: Runs non-root, read-only rootfs, `cap_drop: [ALL]`, custom seccomp profile (`deploy/seccomp.json`), `network_mode: service:web` on internal Docker network `private`.
   - Memory cap: `1536m`, CPU: `1.5`, PIDs: `192`, `shm_size: 256m`, `/tmp` tmpfs: `256m`.
4. **Signed Egress Proxy (`backend/app/egress_proxy.py`, `deploy/egress-proxy.yaml`)**: Only container attached to outbound network `proxy-outbound`. Enforces short-lived HMAC-signed per-origin IPv4 pins (`PROXY_LIFETIME_SECONDS = 30`), `MAX_PROXY_CONNECTIONS = 24` (returns explicit `HTTP 503` when saturated), `MAX_PROXY_BYTES = 9 MiB`. Rejects unsigned requests and private/metadata IPs.

## Key Backend Subsystems

- **Policy & Safety (`url_safety.py`, `policy.py`, `redaction.py`)**: Canonical HTTPS/HTTP validation, credential/control-char stripping, RFC1918/loopback/link-local/`169.254.169.254`/`168.63.129.16`/IPv6-ULA rejection, DNS-over-HTTPS pinning via proxy, token/query redaction.
- **Registry & Verification (`dynamic_registry.py`, `verification.py`, `sites.py`)**: SQLite owner-scoped dynamic registrations, DNS TXT and `.well-known` ownership verification, revocation cancellation of in-flight scans, 30-day history retention (capped at 100 entries/owner).
- **Browser Transport (`network.py`, `asset_routes.py`, `browser_state.py`, `clerk_bootstrap.py`)**:
  - Passive mode: anonymous `GET`/`HEAD` only, cookies/auth headers stripped.
  - Real Browser mode: in-memory first-party cookie jar for consenting HTTPS origins.
  - Authenticated mode: operator-provisioned mode-`0600` session file (`<site_id>.json`) for ownership-verified HTTPS origins, plus optional single-use Clerk Development bootstrap (`<site_id>.clerk.json`) scoped to exact `.clerk.accounts.dev` `POST /v1/dev_browser` with version-only query params, empty body, zero redirects, zero retries, and exact follow-up `GET` allowlist.
  - CDP interception (`asset_routes.py`) validates every redirect hop and records `has_post_data`.
  - Persistent streaming transports (`socket.io`, `engine.io`, `sockjs`, `signalr`, SSE, long-poll) tracked separately from `blocking_in_flight`.
  - Bounded static asset retries (`MAX_ASSET_RETRIES = 3`, `MAX_RETRIES_PER_ASSET = 2`, `3.5s` timeout, `0.25s` backoff, `Connection: close`).
  - Per-source bounded media sampling (`MAX_MEDIA_CHUNKS_PER_SOURCE = 3`, `MAX_MEDIA_CHUNKS = 6`, `512 KiB` chunks).
- **Adaptive Readiness (`readiness.py`, `scan_timing.py`)**:
  - Combines `first-contentful-paint`, solid-background-aware text paint check (skipping gradients/translucent layers), visible media checks, loading/progress signature tracking (`aria-valuenow`, `value`, `style.width`, text), `document.fonts.status`, `document.readyState`, and `blocking_in_flight`.
  - Early exits (with `timed_out=False` and `disposition="policy_restricted"`) for definitively blocked auth initialization, unapproved critical stylesheets/scripts with zero content, and empty HTTP 401/403/407/429 responses.
  - Preserves 2.8s late-script observation floor on entry routes and regression observation; settles already-loaded child routes and HTTP >= 400 fallback documents once quiet.
- **Detection Engine (`detection/`)**: 14 deterministic detectors covering HTTP status, network failures, JS exceptions, overlap, obstruction, mobile overflow, missing accessible names, keyboard navigation, invisible focus, form validation, stuck loading, slow loading, interrupted journeys, and repeated interactions, plus isolated-world `axe-core` WCAG 2.0/2.1 A/AA audits (`accessibility.py`).
- **Benchmarking & Gates (`deploy/benchmark/`)**: `scan.py`, `live.py`, `score_live.py`, `score_public.py`, `report.py`, `suite.py`. `score_live.py` includes `explain_gate_failures()` and `format_gate_report()`.
