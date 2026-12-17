#!/bin/bash
# Shared Compose invocation for releases, systemd and operator checks.
set -euo pipefail
cd "$(dirname "$0")/.."

load_release() {
  test -f .mirror-release || { echo "Run deploy/release.sh to select a release first." >&2; return 1; }
  read -r release mode extra < .mirror-release
  test -z "$extra"
}

compose_release() {
  local sha=$1 profile=$2
  shift 2
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid release SHA." >&2; return 1; }
  local -a files=(-f compose.yaml)
  case "$profile" in
    fixtures) ;;
    dynamic) files+=(-f deploy/egress-proxy.yaml) ;;
    *) echo "Invalid release mode. Use fixtures or dynamic." >&2; return 1 ;;
  esac
  # --env-file supplies Compose interpolation without sourcing secrets as shell code.
  MIRROR_RELEASE="$sha" docker compose --project-name mirror --env-file .env "${files[@]}" "$@"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  exec 9>.mirror-release.lock
  flock 9
  load_release
  compose_release "$release" "$mode" "$@"
fi
