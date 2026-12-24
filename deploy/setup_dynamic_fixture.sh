#!/usr/bin/env bash
set -euo pipefail

: "${RUNNER_TEMP:?RUNNER_TEMP is required}"
TLS_DIR="${RUNNER_TEMP}/mirror-dynamic-tls"
rm -rf "$TLS_DIR"
mkdir -p "$TLS_DIR"
chmod 755 "$TLS_DIR"

openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
  -subj '/CN=Local MIRROR CI' \
  -addext 'subjectAltName=DNS:dns.google,DNS:catalog.mirror-test.example' \
  -keyout "$TLS_DIR/key.pem" \
  -out "$TLS_DIR/cert.pem"

chown 10001:10001 "$TLS_DIR/key.pem" "$TLS_DIR/cert.pem"
chmod 0600 "$TLS_DIR/key.pem"
chmod 0644 "$TLS_DIR/cert.pem"
touch "$TLS_DIR/verify.txt"
chmod 0666 "$TLS_DIR/verify.txt"

echo "MIRROR_DYNAMIC_FIXTURE_TLS=$TLS_DIR" >> "$GITHUB_ENV"
test -s "$TLS_DIR/key.pem"
test -s "$TLS_DIR/cert.pem"
