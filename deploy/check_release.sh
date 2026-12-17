#!/bin/bash
# Exercise release persistence and automatic rollback without starting Docker.
set -euo pipefail
source_root=$(cd "$(dirname "$0")/.." && pwd)
test_root=$(mktemp -d)
trap 'rm -rf -- "$test_root"' EXIT
mkdir -p "$test_root/bin" "$test_root/repo/deploy"
cd "$test_root/repo"
git init --quiet -b main
git config user.email fixture@example.invalid
git config user.name 'MIRROR fixture'
cp "$source_root/deploy/"{stack,release}.sh deploy/
printf 'CHECK CONTAINER\n' > deploy/check_container.py
printf 'CHECK DYNAMIC\n' > deploy/check_dynamic.py
printf '.env\n.mirror-release\n.mirror-release.lock\n.mirror-release.tmp\n' > .gitignore
printf 'old compose\n' > compose.yaml
printf 'old overlay\n' > deploy/egress-proxy.yaml
git add .
git commit --quiet -m old
export FIXTURE_OLD
FIXTURE_OLD=$(git rev-parse HEAD)
printf 'new compose\n' > compose.yaml
printf 'new overlay\n' > deploy/egress-proxy.yaml
git add .
git commit --quiet -m new
export FIXTURE_NEW
FIXTURE_NEW=$(git rev-parse HEAD)
git clone --quiet --bare . "$test_root/origin"
git remote add origin "$test_root/origin"
touch .env
printf '%s dynamic\n' "$FIXTURE_OLD" > .mirror-release

export FIXTURE_LOG="$test_root/commands"
cat > "$test_root/bin/docker" <<'DOCKER'
#!/bin/bash
set -euo pipefail
test "$1" = compose
test -z "${MIRROR_ORIGIN+x}${MIRROR_SERVICE_TOKEN+x}"
shift
files=()
while (( $# )); do
  case "$1" in
    --project-directory) test "$2" = "$PWD"; shift 2 ;;
    --project-name) test "$2" = mirror; shift 2 ;;
    --env-file) test "$2" = .env; shift 2 ;;
    -f) files+=("$2"); shift 2 ;;
    *) break ;;
  esac
done
test "${#files[@]}" = 2
if [[ $MIRROR_RELEASE == "$FIXTURE_OLD" ]]; then
  test "$(cat "${files[0]}")" = 'old compose'
  test "$(cat "${files[1]}")" = 'old overlay'
else
  test "$MIRROR_RELEASE" = "$FIXTURE_NEW"
  test "$(cat "${files[0]}")" = 'new compose'
  test "$(cat "${files[1]}")" = 'new overlay'
fi
case "$1" in
  exec)
    if [[ $3 == gateway ]]; then
      exit 0
    fi
    read -r probe
    printf '%s %s\n' "$MIRROR_RELEASE" "$probe" >> "$FIXTURE_LOG"
    if [[ $probe == 'CHECK DYNAMIC' ]]; then
      test "${FIXTURE_FAIL:-}" != yes
    fi
    ;;
  *)
    printf '%s %s\n' "$MIRROR_RELEASE" "$1" >> "$FIXTURE_LOG"
    ;;
esac
DOCKER
chmod +x "$test_root/bin/docker"
export PATH="$test_root/bin:$PATH"
export MIRROR_ORIGIN=temporary-shell-value MIRROR_SERVICE_TOKEN=temporary-shell-value

if FIXTURE_FAIL=yes bash deploy/release.sh "$FIXTURE_NEW"; then
  echo 'The candidate passed despite a failing proxy smoke test.' >&2
  exit 1
fi
test "$(cat .mirror-release)" = "$FIXTURE_OLD dynamic"
grep -Fx "$FIXTURE_OLD up" "$FIXTURE_LOG"

bash deploy/release.sh "$FIXTURE_NEW"
test "$(cat .mirror-release)" = "$FIXTURE_NEW dynamic"
git switch --quiet --detach "$FIXTURE_OLD"
bash deploy/stack.sh ps
test "$(tail -n 1 "$FIXTURE_LOG")" = "$FIXTURE_NEW ps"
echo 'PASS dynamic mode persistence, protocol smoke gating, and exact-config rollback'

cp "$source_root/deploy/tailscale-serve.sh" deploy/
cat > "$test_root/bin/sudo" <<'SUDO'
#!/bin/bash
exec "$@"
SUDO
cat > "$test_root/bin/tailscale" <<'TAILSCALE'
#!/bin/bash
case "$*" in
  'status --json') printf '%s\n' '{"Self":{"DNSName":"mirror.fixture.example."}}' ;;
  'serve status --json')
    if [[ ${FIXTURE_FUNNEL:-yes} == yes ]]; then
      printf '%s\n' '{"AllowFunnel":{"mirror.fixture.example:443":true}}'
    elif [[ -f "$FIXTURE_LOG.serve" ]]; then
      printf '%s\n' '{"AllowFunnel":{}}'
    else
      printf '%s\n' 'No serve config'
    fi
    ;;
  'serve --bg http://127.0.0.1:3400')
    [[ ${FIXTURE_FUNNEL:-yes} == no ]] || exit 99
    touch "$FIXTURE_LOG.serve"
    ;;
  'serve status') test -f "$FIXTURE_LOG.serve" ;;
  *) exit 99 ;;
esac
TAILSCALE
chmod +x "$test_root/bin/sudo" "$test_root/bin/tailscale"
if result=$(bash deploy/tailscale-serve.sh 2>&1); then
  echo 'Serve setup accepted an endpoint with Funnel enabled.' >&2
  exit 1
fi
[[ $result == *"Funnel is enabled for the MIRROR HTTPS endpoint"* ]]
echo 'PASS private Serve refuses an endpoint with Funnel enabled'
FIXTURE_FUNNEL=no bash deploy/tailscale-serve.sh
test -f "$FIXTURE_LOG.serve"
echo 'PASS initial private Serve setup can start from an empty configuration'
