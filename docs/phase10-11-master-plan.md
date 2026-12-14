# MIRROR Phase 10A–11C Master Plan

**Baseline commit:** `1c2495f0040a42cbad00d68068ae816f45f3b286`  
**Target host:** Microsoft Azure for Students (`mirror-server`, `mirror-rg`, India South Central, Ubuntu 24.04 LTS x86-64, `Standard_B2als_v2` — 2 vCPU, 4 GB RAM, 30 GiB disk).  
**Additional budget:** ₹0 (open-source stack, no paid APIs, no purchased domain, no paid cloud services).

---

## 1. Existing Architecture

- **Gateway (`deploy/gateway.mjs`)**: Node HTTP reverse proxy bound to `127.0.0.1:3400` enforcing HTTP Basic auth (`MIRROR_OWNER`, `MIRROR_PASSWORD_HASH`), `Host` and `Origin` checks, 16 KiB body limit, and `X-Mirror-Gateway` shared secret.
- **Web (`web` service)**: TanStack Start + Nitro + React 19 UI on internal `private` Docker network. Server functions forward validated requests to `MIRROR_BACKEND_URL` (`http://127.0.0.1:8765`) with `X-Mirror-Service-Token`.
- **Scanner (`scanner` service)**: FastAPI + Playwright Chromium running in `network_mode: service:web`, read-only rootfs, `cap_drop: [ALL]`, `seccomp=./deploy/seccomp.json`, `1536m` memory limit, `1.5` CPUs.
- **Networking (`compose.yaml`, `deploy/live.yaml`, `deploy/egress.sh`)**: By default `private` is `internal: true` (no internet). Live inspection requires `deploy/egress.sh <single-public-ipv4>` + `MIRROR_ALLOWED_ORIGINS` + `MIRROR_EGRESS_IPV4` + read-only `/approval` grant files.
- **Existing tests**: Frontend `vitest` (15 files, 149 tests), `tsc --noEmit`, backend `pytest` + `mypy`, and CI container smoke tests.

## 2. Identified Limitations

1. **Static single-IPv4 egress (`deploy/egress.sh`)**: Every new target requires manual `iptables` + Docker network teardown/recreation on the VM.
2. **Manual `/approval` grants**: Routine public passive inspection requires manual file creation in `deploy/approval/`.
3. **Homepage-only passive inspection**: `inspection.py` only observes a single approved homepage without bounded same-origin crawling, SPA hydration readiness, or Core Web Vitals collection.
4. **No cryptographic ownership verification**: No DNS TXT or `.well-known` file challenge to unlock broader verified-owner testing.
5. **Ephemeral history**: Scan history lives in browser `sessionStorage` and is lost on reload.
6. **SSH tunnel dependency**: Accessing `127.0.0.1:3400` from a phone/laptop requires an active SSH tunnel.
7. **No isolated public recruiter demo**: Anonymous visitors cannot explore sample reports/fixtures without gateway credentials.

## 3. Proposed Architecture

1. **Phase 10A — Dynamic Website Registration & Authorisation**:
   - Authoritative backend URL canonicalisation & SSRF rejection (`backend/app/url_safety.py`).
   - Three inspection modes: `public_passive`, `verified_owner` (DNS TXT or `/.well-known/mirror-verification.txt` challenge), and `controlled_fixture`.
   - Persistent SQLite-backed website registry (`backend/app/registry.py`) with owner isolation, time-limited revocable verification, and state transitions.
   - Integrated frontend workflow in `src/components/managed-sites.tsx` and `/scan/new`.
2. **Phase 10B — Policy-Enforcing Egress Proxy & Browser Isolation**:
   - Dedicated `egress-proxy` service on `edge` + `private` networks; `scanner` remains on `internal: true` (`network_mode: service:web`) with zero direct internet access.
   - Proxy validates every HTTP/HTTPS/WebSocket destination, resolves DNS once, pins the resolved IP, blocks RFC1918/loopback/link-local/`169.254.169.254`/`168.63.129.16`, revalidates redirects, and fails closed.
3. **Phase 10C — Real-World Compatibility & Bounded Crawling**:
   - Bounded rendering readiness (DOM stability, SPA hydration markers, configurable window, explicit status: `complete`, `partial`, `timed_out`, `blocked_policy`, `blocked_site`).
   - Controlled WebSocket policy for Streamlit (`wss://` only when verified/authorised, message/duration caps).
   - Scope-aware bounded BFS crawler, expanded detectors, Web Vitals/performance metrics, and redacted evidence.
4. **Phase 10D — Validation & Portable Regression**:
   - Portable Playwright `.spec.ts` export with configurable `BASE_URL` (no hardcoded fixture ports).
   - Reproducible evaluation harness (`precision`, `recall`, `F1`, memory, duration) and JSON/Markdown/Playwright exports.
5. **Phase 11A — Permanent Private HTTPS**:
   - Tailscale Serve (`tailscale serve --bg http://127.0.0.1:3400`) + gateway `Host`/`Origin`/proxy header validation + setup/rollback scripts.
6. **Phase 11B — Production Reliability, Persistence & Recovery**:
   - `systemd` unit for fail-closed startup, SQLite persistence with retention/quotas, structured redacted logs, `/health/metrics`, and Azure cost/shutdown runbooks.
7. **Phase 11C — Public Recruiter Demonstration**:
   - Static/isolated public demo mode (no access to private scanner or registry) + updated `README.md` and `docs/architecture.md`, `threat-model.md`, `deployment.md`, `evaluation.md`, `recovery.md`, `public-demo.md`.

## 4. Threat Model Summary

- **Untrusted inputs**: Submitted URLs, DNS responses, HTTP redirects, HTML/JS/CSS, WebSockets, downloads.
- **Key mitigations**: Fail-closed egress proxy, dual-stack IPv4/IPv6 private/metadata blocking, DNS-pinning against rebinding, non-root sandboxed Chromium (never `--no-sandbox`), 1 concurrent scan default, response/download/time caps, credential/token redaction, owner isolation.

## 5. Implementation Sequence & Branches

1. `phase-10a-dynamic-registration`
2. `phase-10b-secure-egress`
3. `phase-10c-live-scanning`
4. `phase-10d-validation-regression`
5. `phase-11a-private-https`
6. `phase-11b-production-reliability`
7. `phase-11c-public-demo`

## 6. Performance Constraints (Azure `Standard_B2als_v2`)

- 2 vCPU, 4 GB RAM: default `MAX_CONCURRENT_SCANS=1`, scanner `mem_limit: 1536m`, `cpus: 1.5`, `pids_limit: 192`.
- Conservative page/request/response budgets to prevent OOM kills.

## 7. Acceptance Criteria & Rollback Strategy

- Each phase must pass all existing + new unit, security, and build checks before merging to `main`.
- Rollback: `git checkout <previous-sha>` + `bash deploy/release.sh <previous-sha>` with `docker compose down` (preserving `registry` volume).
