#!/bin/bash
# Run once on a dedicated Docker Engine host with the iptables backend.
# The network MUST be new, empty and IPv4-only. Refuse to reuse stale rules.
set -euo pipefail
cd "$(dirname "$0")/.."
pin=${1:?Supply one administrator-reviewed public IPv4 address}
python3 - "$pin" <<'PY'
import ipaddress, sys
ip = ipaddress.IPv4Address(sys.argv[1])
if not ip.is_global or ip.is_multicast or str(ip) == "168.63.129.16":
    raise SystemExit("Forbidden address")
PY
iptables -w -S DOCKER-USER >/dev/null
iptables -w -C FORWARD -j DOCKER-USER
if docker network inspect mirror-restricted >/dev/null 2>&1 || ip link show br-mirror >/dev/null 2>&1 ||
   iptables -w -S DOCKER-USER | grep -q 'br-mirror' || iptables -w -S INPUT | grep -q 'br-mirror'; then
  echo "Review and remove the old isolated network and its rules first." >&2
  exit 1
fi
# Deny before the bridge exists. Limit these rules to its incoming interface.
iptables -w -I INPUT 1 -i br-mirror -j DROP
iptables -w -I DOCKER-USER 1 -i br-mirror -j DROP
iptables -w -I DOCKER-USER 1 -i br-mirror -p tcp -d "$pin" --dport 443 -j ACCEPT
docker network create --driver bridge --ipv6=false --opt com.docker.network.bridge.name=br-mirror mirror-restricted
test "$(docker network inspect -f '{{.EnableIPv6}}' mirror-restricted)" = false
iptables -w -C FORWARD -j DOCKER-USER
iptables -w -C DOCKER-USER -i br-mirror -j DROP
iptables -w -C DOCKER-USER -i br-mirror -p tcp -d "$pin" --dport 443 -j ACCEPT
iptables -w -C INPUT -i br-mirror -j DROP
