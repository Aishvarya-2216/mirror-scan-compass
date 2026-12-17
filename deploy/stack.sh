#!/bin/bash
# Shared Compose invocation for releases, systemd and operator checks.
set -euo pipefail
cd "$(dirname "$0")/.."

load_release() {
  test -f .mirror-release || { echo "Run deploy/release.sh to select a release first." >&2; return 1; }
  read -r release mode extra < .mirror-release
  [[ -z "$extra" && $release =~ ^[0-9a-f]{40}$ ]] || {
    echo "Invalid .mirror-release state." >&2
    return 1
  }
  case "$mode" in fixtures|dynamic) ;; *) echo "Invalid .mirror-release mode." >&2; return 1 ;; esac
}

compose_release() (
  local sha=$1 profile=$2
  shift 2
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid release SHA." >&2; return 1; }
  # Restore the Compose definitions belonging to the selected images. Keep the
  # existing project directory, registry volume, approvals and .env in place.
  umask 077
  local config_directory
  config_directory=$(mktemp -d) || return 1
  trap 'rm -rf -- "$config_directory"' EXIT
  git show "$sha:compose.yaml" > "$config_directory/compose.yaml" || return 1
  local -a files=(-f "$config_directory/compose.yaml")
  case "$profile" in
    fixtures) ;;
    dynamic)
      git show "$sha:deploy/egress-proxy.yaml" > "$config_directory/egress-proxy.yaml" || return 1
      files+=(-f "$config_directory/egress-proxy.yaml")
      ;;
    *) echo "Invalid release mode. Use fixtures or dynamic." >&2; return 1 ;;
  esac
  # --env-file supplies Compose interpolation without sourcing secrets as shell code.
  MIRROR_RELEASE="$sha" docker compose --project-directory "$PWD" --project-name mirror     --env-file .env "${files[@]}" "$@"
)

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  exec 9>.mirror-release.lock
  flock 9
  load_release
  compose_release "$release" "$mode" "$@"
fi
