#!/bin/bash
# Run manually from a reviewed checkout on main's history.
set -euo pipefail
source "$(dirname "$0")/stack.sh"

sha=${1:?Supply the full reviewed main commit ID}
test "$sha" = "$(git rev-parse HEAD)"
git fetch origin main
git merge-base --is-ancestor "$sha" origin/main
test -z "$(git status --porcelain --untracked-files=normal)"
test -f .env

exec 9>.mirror-release.lock
flock 9
previous_sha=
previous_mode=
if [[ -f .mirror-release ]]; then
  load_release
  previous_sha=$release
  previous_mode=$mode
fi
profile=${2:-${previous_mode:-}}
case "$profile" in
  fixtures|dynamic) ;;
  *) echo "Choose fixtures or dynamic for the first managed release." >&2; exit 1 ;;
esac

compose_release "$sha" "$profile" config --quiet
compose_release "$sha" "$profile" build web scanner
if ! compose_release "$sha" "$profile" up -d --wait --wait-timeout 150 --pull never --no-build --remove-orphans ||
   ! compose_release "$sha" "$profile" exec -T scanner python - < deploy/check_container.py; then
  if [[ -n $previous_sha ]]; then
    echo "Candidate failed. Restoring $previous_sha ($previous_mode)." >&2
    compose_release "$previous_sha" "$previous_mode" up -d --wait --wait-timeout 150 --pull never --no-build --remove-orphans
  else
    echo "Candidate failed. Stopping the first managed release and retaining its volumes." >&2
    compose_release "$sha" "$profile" down --remove-orphans
  fi
  exit 1
fi

umask 077
printf '%s %s\n' "$sha" "$profile" > .mirror-release.tmp
mv -f .mirror-release.tmp .mirror-release
compose_release "$sha" "$profile" ps
echo "Healthy private release $sha ($profile). Complete the authenticated smoke test."
