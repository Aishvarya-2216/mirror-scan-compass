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

Only for an **ownership-verified** registration using an isolated **Development** Clerk instance (`.clerk.accounts.dev`) with synthetic data:

1. Provision `/state/test-sessions/<32-hex-site-id>.json` (`chmod 0600`, expiry ≤ 1 hour).
2. Provision `/state/test-sessions/<32-hex-site-id>.clerk.json` (`chmod 0600`, `enabled: true`, exact HTTPS `registered_site_origin`, exact `isolated_frontend_api_origin` ending in `.clerk.accounts.dev`, expiry ≤ 1 hour, exact `allowed_followup_get_paths`).
3. Approve the exact `.clerk.accounts.dev` origin in `dependency_origins` for that scan.
4. Remove both files and revoke the test session immediately after validation.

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
