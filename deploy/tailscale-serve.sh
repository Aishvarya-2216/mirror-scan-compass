#!/bin/bash
# Phase 11A: Configure private HTTPS via Tailscale Serve (never Funnel).
# Prerequisite: owner has interactively run `sudo tailscale up`.
set -euo pipefail

if ! command -v tailscale >/dev/null 2>&1; then
  echo "Install Tailscale first: https://tailscale.com/download/linux" >&2
  exit 1
fi

dns_name=$(sudo tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
if [ -z "$dns_name" ]; then
  echo "Tailscale DNSName is empty. Run 'sudo tailscale up' first." >&2
  exit 1
fi

sudo tailscale serve --bg http://127.0.0.1:3400
sudo tailscale serve status
echo "Private HTTPS active at: https://${dns_name}"
echo "Ensure MIRROR_ORIGIN=https://${dns_name} is set in .env and re-run deploy/release.sh."
