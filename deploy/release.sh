#!/bin/bash
# Run manually from a reviewed main checkout for a fixture-only private release.
set -euo pipefail
cd "$(dirname "$0")/.."
sha=$(git rev-parse HEAD)
test "$sha" = "${1:?Supply the full reviewed main commit ID}"
git fetch origin main
git merge-base --is-ancestor "$sha" origin/main
test -z "$(git status --porcelain --untracked-files=normal)"
test -f .env
export MIRROR_RELEASE="$sha"
docker compose -f compose.yaml config --quiet
docker compose -f compose.yaml build web scanner
docker compose -f compose.yaml up -d --wait --wait-timeout 150 --pull never --no-build
docker compose -f compose.yaml exec -T scanner python - < deploy/check_container.py
docker compose -f compose.yaml ps
echo "Healthy private release $sha. Complete the authenticated mobile smoke test before enabling access."
