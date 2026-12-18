#!/usr/bin/env bash
# Run real Chromium with the Azure Compose configuration in a disposable project.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 3 || "${1:-}" == "--help" ]]; then
  printf 'Usage: %s OUTPUT.json [SHARD [SHARD_COUNT]]\n' "$0"
  if [[ "${1:-}" == "--help" ]]; then exit 0; fi
  exit 2
fi
output=$(realpath -m -- "$1")
shard=${2:-0}
shards=${3:-1}
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
src="$repo/deploy/benchmark"
revision=$(git -C "$repo" rev-parse HEAD)
scratch=$(mktemp -d)
project="mirror-bench-$(basename "$scratch" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')"
stack=(docker compose --project-directory "$repo" --project-name "$project"
  --env-file "$scratch/compose.env" -f "$repo/compose.yaml"
  -f "$repo/deploy/egress-proxy.yaml" -f "$src/compose.yaml")
started=0
cleanup() {
  result=$?
  if [[ "$started" == 1 ]]; then
    if [[ "$result" != 0 ]]; then "${stack[@]}" logs --tail=40 >&2 || true; fi
    "${stack[@]}" down -v --remove-orphans >&2 || true
  fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT
unset MIRROR_OWNER MIRROR_PASSWORD_HASH MIRROR_GATEWAY_KEY MIRROR_SERVICE_TOKEN MIRROR_ORIGIN MIRROR_RELEASE
unset BENCHMARK_SRC BENCHMARK_TLS
# Stage a read-only copy so benchmark files and mounted assets do not need changes on the host.
mkdir -p "$scratch/tls" "$scratch/frameworks" "$(dirname -- "$output")"
chmod 0711 "$scratch"
cp -R "$src"/frameworks/*.mjs "$src"/frameworks/package*.json "$scratch/frameworks/"
npm ci --prefix "$scratch/frameworks" --cache "$scratch/npm" --no-audit --no-fund >&2
npm run build --prefix "$scratch/frameworks" >&2
chmod -R a+rX "$scratch/frameworks/dist"
chmod 0755 "$scratch/frameworks" "$scratch/tls"
openssl req -x509 -nodes -newkey rsa:2048 -days 1 -subj '/CN=Disposable MIRROR benchmark' \
  -addext 'subjectAltName=DNS:dns.google,DNS:*.bench.mirror-test.example' \
  -keyout "$scratch/tls/key.pem" -out "$scratch/tls/cert.pem" 2>"$scratch/openssl.log"
chmod 0444 "$scratch/tls/"*.pem
mkdir "$scratch/driver"
cp "$src"/{suite,site,scan}.py "$scratch/driver/"
chmod 0755 "$scratch/driver"
chmod 0444 "$scratch/driver/"*.py
mv "$scratch/frameworks/dist" "$scratch/driver/bundles"
mv "$scratch/tls" "$scratch/driver/tls"
(
  umask 077
  {
    printf 'MIRROR_OWNER=benchmark\nMIRROR_ORIGIN=http://127.0.0.1:3400\nMIRROR_RELEASE=%s\n' "$project"
    printf 'BENCHMARK_SRC=%s\nBENCHMARK_TLS=%s\n' "$scratch/driver" "$scratch/driver/tls"
    for key in MIRROR_PASSWORD_HASH MIRROR_GATEWAY_KEY MIRROR_SERVICE_TOKEN; do
      printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
    done
  } > "$scratch/compose.env"
)
"${stack[@]}" build web scanner >&2
started=1
"${stack[@]}" up -d --wait --wait-timeout 150 --pull never --no-build >&2
for service in gateway web scanner egress-proxy benchmark-fixture; do
  test -z "$(docker port "$("${stack[@]}" ps -q "$service")")"
done
for network in private proxy-link fixture-outbound; do
  test "$(docker network inspect "${project}_${network}" --format '{{.Internal}}')" = true
done
"${stack[@]}" exec -T scanner python - < "$repo/deploy/check_dynamic.py" >&2
"${stack[@]}" exec -T scanner python /benchmark/scan.py --revision "$revision" \
  --shard "$shard" --shards "$shards" > "$scratch/result.json"
mv -- "$scratch/result.json" "$output"
