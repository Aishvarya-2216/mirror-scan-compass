#!/usr/bin/env bash
# Invoke through Azure RunShellScript on the existing MIRROR VM as root.
set -euo pipefail

operation=${1:-}
expected=${2:-}
[[ $operation == deploy || $operation == verify || $operation == smoke || $operation == rollback ]] || {
  echo "Usage: $0 deploy|verify|smoke|rollback FULL_REVIEWED_SHA" >&2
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
if [[ $operation == deploy || $operation == rollback ]]; then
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
if [[ $operation == smoke ]]; then
  umask 077
  evidence=$(mktemp -d /tmp/mirror-live-smoke.XXXXXXXX)
  driver=$(bash deploy/stack.sh exec -T scanner mktemp -d /tmp/mirror-live-driver.XXXXXXXX)
  [[ $driver =~ ^/tmp/mirror-live-driver\.[A-Za-z0-9]+$ ]]
  trap 'bash deploy/stack.sh exec -T scanner rm -rf -- "$driver"' EXIT
  for file in scan.py suite.py live.py authorized-compatibility.json; do
    bash deploy/stack.sh exec -T scanner sh -c 'cat > "$1"' sh "$driver/$file" < "deploy/benchmark/$file"
  done
  bash deploy/stack.sh exec -T scanner python "$driver/live.py" "$driver/authorized-compatibility.json" \
    --owner-permission --existing-only > "$evidence/live.json"
  printf 'Private live evidence saved to %s/live.json\n' "$evidence"
  python3 - "$evidence/live.json" <<'SMOKE'
import json
import sys
sys.path.insert(0, "deploy/benchmark")
from score_live import release_gates, score
metrics = score(json.load(open(sys.argv[1])))
gates = release_gates(metrics)
metrics.pop("entries")
print(json.dumps({"gates": gates, "metrics": metrics}, indent=2))
raise SystemExit(not all(gates.values()))
SMOKE
fi
OPERATE

systemctl is-active mirror.service
tailscale serve status
