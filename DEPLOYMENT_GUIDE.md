# MIRROR Deployment Guide

Consolidates [docs/deployment.md](docs/deployment.md), [docs/recovery.md](docs/recovery.md), and [docs/browser-session-scans.md](docs/browser-session-scans.md).

## Prerequisites

- Ubuntu Linux host (4 GB RAM minimum for `Standard_B2als_v2`; 1 concurrent live scan)
- Docker Engine + Docker Compose v2.24.4+
- Tailscale (private tailnet HTTPS via Serve; **do not** enable Funnel)

## Deploy a Reviewed Release

```bash
cd /home/azureuser/mirror-scan-compass
git fetch origin main
git switch --detach <FULL_REVIEWED_MAIN_SHA>

test -f .env || python3 deploy/init.py
chmod 600 .env

bash deploy/tailscale-serve.sh --origin
# Set MIRROR_ORIGIN in .env to the exact printed HTTPS origin.

bash deploy/release.sh "$(git rev-parse HEAD)" dynamic
sudo install -m 0644 deploy/mirror.service /etc/systemd/system/mirror.service
sudo systemctl daemon-reload
sudo systemctl enable --now mirror.service
bash deploy/tailscale-serve.sh
bash deploy/stack.sh ps
```

## Verify Health & Security Boundaries

```bash
sudo systemctl status mirror.service --no-pager
bash deploy/stack.sh exec -T scanner python - < deploy/check_container.py
bash deploy/stack.sh exec -T scanner python - < deploy/check_dynamic.py
sudo tailscale serve status
```

`check_dynamic.py` verifies authenticated API access, metadata IP rejection, and proxy default-deny behavior without contacting any external target.

## Optional Isolated Clerk Development Bootstrap

Use this only for an **ownership-verified** registration and an isolated **Development** Clerk instance (`.clerk.accounts.dev`) containing synthetic data:

1. In the Clerk Dashboard, create a separate Development instance for each site (ExpenseAI, SenTinal, and SplitSetGo). Do not select or reuse a Production instance, and use only synthetic test data.
2. In each instance, configure the exact registered site origin as an allowed/authorized origin. From **API Keys**, record the instance's Frontend API URL; it must be the exact HTTPS `.clerk.accounts.dev` origin. Do not use or export a Clerk secret key.
3. In MIRROR, register and ownership-verify the site. Record its 32-character site ID and exact HTTPS origin.
4. On the scanner host, provision `/state/test-sessions/<site-id>.json` with the operator-approved session cookies and reviewed paths. Set `expires_at` to no more than one hour ahead and permissions to `0600`.
5. Provision `/state/test-sessions/<site-id>.clerk.json` with `enabled: true`, the exact `registered_site_origin`, exact `isolated_frontend_api_origin`, an `authorization_expires_at` no more than one hour ahead, and only the exact paths in `allowed_followup_get_paths` (normally `["/v1/client"]`). Set permissions to `0600`. The file is a narrow one-use authorization, not a Clerk API credential.
6. For the authenticated inspection, explicitly approve that exact Frontend API origin in `dependency_origins`, set `dependencies_confirmed: true`, and confirm browser-session permission. Do not add wildcard origins.
7. Remove both files and revoke the test session immediately after validation.

**GitHub Actions secrets:** none are needed for this setup. The current benchmark workflows do not run authenticated Clerk scans; the private session-cookie file is provisioned on the scanner host and must not be uploaded as an Actions artifact or stored in the repository. Do not send cookies, tokens, or secret keys in chat, issues, or workflow inputs.

## Rollback

Follow [docs/recovery.md](docs/recovery.md) using the previous full SHA recorded in `.mirror-release`. `deploy/stack.sh` loads Compose definitions from the selected commit while preserving `.env` and the `mirror_registry` volume.

## Reproducing Benchmarks

```bash
# Controlled 150-scan production Compose benchmark
bash deploy/benchmark/validate.sh /tmp/mirror-benchmark/result.json

# GitHub Actions (full controlled + live + public practice)
gh workflow run production-benchmark.yml --ref <branch> \
  -f owner_permission=true -f public_benchmark=true
```
