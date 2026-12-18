#!/usr/bin/env bash
# Invoke through Azure RunShellScript on the existing MIRROR VM as root.
set -euo pipefail

operation=${1:-}
expected=${2:-}
[[ $operation == deploy || $operation == verify || $operation == rollback ]] || {
  echo "Usage: $0 deploy|verify|rollback FULL_REVIEWED_SHA" >&2
  exit 2
}
[[ $expected =~ ^[0-9a-f]{40}$ ]] || { echo "Supply the full reviewed release SHA." >&2; exit 2; }

repo=/home/azureuser/mirror-scan-compass
operator=azureuser
test "$(id -u)" = 0
test -S /var/run/docker.sock
test "$(stat -c %U "$repo")" = "$operator"
getent group docker >/dev/null
primary_group=$(id -gn "$operator")
systemctl is-active docker.service

# Use the repository owner and the systemd unit's Docker group for every Git
# and Docker operation. No global safe.directory or Docker socket changes.
runuser -u "$operator" -g "$primary_group" -G docker -- bash -s -- "$repo" "$operation" "$expected" <<'OPERATE'
set -euo pipefail
cd "$1"
operation=$2
expected=$3
docker info --format 'Docker server {{.ServerVersion}}'
if [[ $operation != verify ]]; then
  test -z "$(git status --porcelain --untracked-files=normal)"
  previous=$(cat .mirror-release)
  printf 'Previous release %s\n' "$previous"
  git fetch origin main
  git merge-base --is-ancestor "$expected" origin/main
  git switch --detach "$expected"
  bash deploy/release.sh "$expected" dynamic
fi
read -r running mode < .mirror-release
test "$running" = "$expected" && test "$mode" = dynamic
test "$(git rev-parse HEAD)" = "$expected"
bash deploy/stack.sh ps
for service in gateway web scanner egress-proxy; do
  container=$(bash deploy/stack.sh ps -q "$service")
  test -n "$container"
  test "$(docker inspect --format '{{.State.Running}}' "$container")" = true
  test "$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$container")" = healthy
  image=$(docker inspect --format '{{.Config.Image}}' "$container")
  test "${image##*:}" = "$expected"
done
bash deploy/stack.sh exec -T scanner python - < deploy/check_dynamic.py
printf 'Verified private dynamic release %s\n' "$expected"
OPERATE

systemctl is-active mirror.service
tailscale serve status
