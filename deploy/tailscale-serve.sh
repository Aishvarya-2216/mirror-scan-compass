#!/bin/bash
# Phase 11A: Configure private HTTPS via Tailscale Serve (never Funnel).
# Prerequisite: owner has interactively run `sudo tailscale up`.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v tailscale >/dev/null 2>&1; then
  echo "Install Tailscale first: https://tailscale.com/download/linux" >&2
  exit 1
fi

dns_name=$(sudo tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
if [ -z "$dns_name" ]; then
  echo "Tailscale DNSName is empty. Run 'sudo tailscale up' first." >&2
  exit 1
fi

origin="https://${dns_name}"
if [[ ${1:-} == --origin ]]; then
  printf '%s\n' "$origin"
  exit 0
fi

require_private_https() {
  sudo tailscale serve status --json | python3 -c '
import json
import sys

status = sys.stdin.read().strip()
if status.rstrip(".").lower() == "no serve config":
    sys.exit(0)
config = json.loads(status) or {}
if (config.get("AllowFunnel") or {}).get(sys.argv[1]):
    sys.exit("Funnel is enabled for the MIRROR HTTPS endpoint. Resolve that before configuring private Serve.")
' "${dns_name}:443"
}

require_private_https
# The gateway health check uses the expected Host. Confirm the active release
# agrees before changing Tailscale's persistent Serve configuration.
bash deploy/stack.sh exec -T gateway node -e '
  if (process.env.MIRROR_ORIGIN !== process.argv[1]) {
    console.error("Set MIRROR_ORIGIN in .env and release the stack before configuring Serve.");
    process.exit(1);
  }
' "$origin"
sudo tailscale serve --bg http://127.0.0.1:3400
require_private_https
sudo tailscale serve status
echo "Private HTTPS active at: https://${dns_name}"
