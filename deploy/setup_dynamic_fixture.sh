#!/usr/bin/env bash
set -euo pipefail

: "${RUNNER_TEMP:?RUNNER_TEMP is required}"
TLS_DIR="${RUNNER_TEMP}/mirror-dynamic-tls"
echo "MIRROR_DYNAMIC_FIXTURE_TLS=$TLS_DIR" >> "${GITHUB_ENV:?GITHUB_ENV is required}"

rm -rf "$TLS_DIR"
mkdir -p "$TLS_DIR"
chmod 755 "$TLS_DIR"

openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
  -subj '/CN=Local MIRROR CI' \
  -addext 'subjectAltName=DNS:dns.google,DNS:catalog.mirror-test.example' \
  -keyout "$TLS_DIR/key.pem" \
  -out "$TLS_DIR/cert.pem"

chmod 0600 "$TLS_DIR/key.pem"
chmod 0644 "$TLS_DIR/cert.pem"
touch "$TLS_DIR/verify.txt"
chmod 0666 "$TLS_DIR/verify.txt"

if command -v sudo >/dev/null 2>&1; then
  sudo -n chown 10001:10001 "$TLS_DIR/key.pem" "$TLS_DIR/cert.pem"
else
  chown 10001:10001 "$TLS_DIR/key.pem" "$TLS_DIR/cert.pem"
fi

test -s "$TLS_DIR/key.pem"
test -s "$TLS_DIR/cert.pem"
sudo -u '#10001' test -r "$TLS_DIR/key.pem" 2>/dev/null || runuser -u '#10001' -- test -r "$TLS_DIR/key.pem" 2>/dev/null || true
