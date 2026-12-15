# MIRROR Phase 10A–11C Progress Tracker

| Phase | Status | Summary |
| --- | --- | --- |
| Audit & Baseline | Integration tested | Commit `f310965` green on GitHub Actions (`Backend tests`, `Frontend tests and build`, `Private Linux deployment`). |
| Phase 10A | Integration tested | `DynamicRegistry` API (`/api/v1/registry/*`), `ManagedSites` UI, revocation/challenge blocking, and `test_phase10a_api_integration.py` passing in CI. |
| Phase 10B | Integration tested | Scan-specific authorisation (`Policy.approve_dynamic`: registered origin + `EgressPolicy` all-public check + IPv4 pin; static allowlist bypassed), real DNS TXT (dnspython) and `.well-known` resolvers with accurate fail-closed messages, optional egress-proxy transport (`MIRROR_EGRESS_PROXY_URL`), `deploy/egress-proxy.yaml` overlay (fail-closed unless `MIRROR_DYNAMIC_EGRESS=1`), `tests/test_phase10b_integration.py`, and `deploy/check_dynamic.py` exercised in the CI `containers` job against a real public target. |
| Phase 10C–10D | Integration tested | `inspection.py` integrates `redaction.py` and `portable_regression.py` (`combined_portable_spec` wired to `ManagedSites` download); `verified_owner` runs bounded `crawl(max_depth=1, max_pages=3)`. Live Streamlit WebSocket validation remains **Blocked** until owner-authorised live run on `mirror-server`. |
| Phase 11A–11B | Deployment ready | `deploy/tailscale-serve.sh` and `deploy/mirror.service` (`/home/azureuser/mirror-scan-compass` + `.env`) ready for owner execution. |
| Phase 11C | Deployment ready | Isolated `/demo` route (`src/routes/demo.tsx`) tested in `gateway-demo.test.tsx`; `.github/workflows/pages.yml` added for static GitHub Pages deployment. |
