# MIRROR Threat Model

- **SSRF & Metadata Exposure**: `url_safety.py` and `egress_proxy.py` reject non-HTTP(S) schemes, embedded credentials, localhost, RFC1918, link-local, `169.254.169.254`, `168.63.129.16`, IPv6 ULA/loopback, and non-standard ports.
- **DNS Rebinding**: `EgressPolicy` resolves DNS once, verifies every returned IP via `is_public_ip()`, and pins the resolved IP for the connection.
- **Browser Isolation**: Sandboxed Chromium (`--no-sandbox` never used), fresh contexts per job, `pids_limit: 192`, `mem_limit: 1536m`, `cpus: 1.5`.
- **Credential & Token Leakage**: `redaction.py` strips embedded credentials, sensitive query parameters, and Bearer/Basic tokens from evidence.
- **Residual Risks**: Public passive inspection still relies on operator-enforced egress policy; `Standard_B2als_v2` (4 GB RAM) limits concurrency to 1 active browser scan.
