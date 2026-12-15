# MIRROR Architecture

MIRROR separates untrusted browser execution from the private web UI and authentication gateway:

1. **Private Gateway (`deploy/gateway.mjs`)**: Bound to `127.0.0.1:3400` (fronted privately via Tailscale Serve HTTPS). Enforces Basic Auth, `Host`/`Origin` validation, 16 KiB body cap, and `X-Mirror-Gateway`.
2. **Web UI (`src/`, TanStack Start + Nitro)**: Serves the monochrome workbench and proxies validated requests to FastAPI with `X-Mirror-Service-Token`.
3. **Scanner (`backend/app/`, FastAPI + Playwright Chromium)**: Runs non-root, read-only rootfs, `cap_drop: [ALL]`, seccomp profile, `network_mode: service:web` on an internal Docker network (`private`).
4. **Dynamic Registration & Egress (`url_safety.py`, `verification.py`, `dynamic_registry.py`, `egress_proxy.py`, `policy.py:approve_dynamic`)**: Enforces URL canonicalisation, real DNS TXT / `.well-known` ownership verification (dnspython + DNS-pinned HTTPS fetch), SQLite-backed owner-isolated state, per-scan authorisation against the registered origin with all-public DNS validation and IPv4 pinning, and an optional policy-enforcing egress proxy (`deploy/egress-proxy.yaml`) as the scanner's only route to public hosts. Dynamic inspection is fail-closed unless `MIRROR_DYNAMIC_EGRESS=1`; the static origin allowlist never authorises dynamic registrations.
