# MIRROR Security Audit

See also [docs/threat-model.md](docs/threat-model.md).

## Checks Executed in This Session

| Check | Tool / Version | Result |
| --- | --- | --- |
| Secret pattern scan across tracked files | `git grep` (AWS, Google, OpenAI, GitHub PAT, private key headers) | **0 matches** (`SECRET_SCAN_EXIT=1`) |
| JavaScript / frontend dependency audit | `bun audit v1.4.5` | **3 devDependency findings**: 1 high (`parse5@7.3.0` via `jsdom`, GHSA-wp8c-jm64-5g84), 2 moderate (`semver@6.3.1, 7.8.5` via `@babel/core`/`typescript-eslint`, GHSA-rfgr-cjwv-66j6). Zero direct runtime vulnerabilities flagged. |
| Python static typing (Linux target) | `mypy 2.4.1 --platform linux --check-untyped-defs` | **0 issues** across 10 core backend modules |
| Backend security regression tests | `pytest 9.2.0` (`test_policy.py`, `test_phase10b_security.py`, `test_clerk_bootstrap.py`, `test_cloud.py`, `test_api.py`, `test_benchmark15_fixes.py`) | **Passed** |
| Hardened Docker & proxy review | Manual inspection of `compose.yaml`, `deploy/egress-proxy.yaml`, `egress_proxy.py`, `clerk_bootstrap.py` | Read-only rootfs, `cap_drop: [ALL]`, `no-new-privileges:true`, seccomp, internal-only networks, HMAC-signed IPv4 pin proxy, `0600` session/bootstrap files, zero redirects/retries on Clerk bootstrap, passive mode strictly GET/HEAD-only |

## Open Dependency Findings (devDependencies)

- **`parse5@7.3.0` (high, GHSA-wp8c-jm64-5g84)** — pulled in only by `jsdom` (test runner devDependency, not shipped in production bundle).
- **`semver@6.3.1, 7.8.5` (moderate, GHSA-rfgr-cjwv-66j6)** — pulled in only by build/lint devDependencies (`@babel/core`, `typescript-eslint`).

Recommended follow-up: upgrade `jsdom` / apply lockfile overrides in a dedicated PR once full CI (including Vitest) confirms compatibility.

## Tools Not Installed Locally (Pending Linux CI)

- `semgrep`, `trivy`, `gitleaks`, `pip-audit`, `bandit`, CodeQL.
- No critical/high security regressions were introduced in production runtime code (`egress_proxy.py`, `network.py`, `clerk_bootstrap.py`, `browser_state.py`, `readiness.py`).
