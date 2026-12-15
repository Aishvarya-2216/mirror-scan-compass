# MIRROR Deployment Guide (Azure Ubuntu 24.04)

Target VM: `mirror-server` (`mirror-rg`, India South Central, `Standard_B2als_v2`, 2 vCPU, 4 GB RAM, 30 GiB).

1. **Bootstrap**: `python3 deploy/init.py` (generates `.env` secrets).
2. **Release**: `bash deploy/release.sh <REVIEWED_MAIN_SHA>`.
3. **Private HTTPS**: Run `sudo tailscale up` interactively, then `bash deploy/tailscale-serve.sh`, set `MIRROR_ORIGIN=https://<tailscale-dns>` in `.env`, and re-run `deploy/release.sh`.
4. **Boot Persistence**: Copy `deploy/mirror.service` to `/etc/systemd/system/mirror.service` and run `sudo systemctl enable --now mirror.service`.
5. **Cost Control**: Deallocate the VM when idle (`az vm deallocate -g mirror-rg -n mirror-server`). A stopped VM cannot serve live scans.

## Dynamic website inspection (Phase 10B)

Dynamic registrations (`/api/v1/registry/*`, Managed Sites UI) are authorised
**per scan** — never by `MIRROR_ALLOWED_ORIGINS`. The flow is:

1. The registered origin is re-canonicalised and matched exactly.
2. `EgressPolicy` resolves the host once; if **any** A/AAAA answer is
   non-public (private, loopback, link-local, cloud metadata
   `169.254.169.254`/`168.63.129.16` included) the scan is refused.
3. The first public IPv4 answer is pinned and used for every connection
   (no re-resolution → no DNS-rebinding window), or the connection is made
   via the egress proxy, which revalidates and pins again at CONNECT time.
4. Chromium has no network egress at all (dead proxy, `MAP * ~NOTFOUND`,
   offline contexts, route interception); only the scanner's bounded
   fetcher (40 requests / 8 MiB per scan) reaches the pinned address.

Ownership verification uses real resolvers: DNS TXT via dnspython against
the deployment's configured nameservers, falling back to DNS-over-HTTPS
through the egress proxy when the container's embedded DNS cannot answer
TXT or address queries (the scanner network has no direct route to public
resolvers; the recorded-address check in `approve_dynamic` uses the same
fallback), or an
HTTPS `.well-known` fetch to
a DNS-pinned public address. Failures are reported accurately — a missing
record says which record is expected; "resolver unavailable" appears only
when DNS genuinely cannot be reached.

### Enable on the Azure VM

```bash
git pull
export MIRROR_RELEASE=$(git rev-parse HEAD)
docker compose -f compose.yaml -f deploy/egress-proxy.yaml build scanner
docker compose -f compose.yaml -f deploy/egress-proxy.yaml up -d --wait
docker compose -f compose.yaml -f deploy/egress-proxy.yaml exec -T scanner python - < deploy/check_dynamic.py
```

The overlay sets `MIRROR_DYNAMIC_EGRESS=1` and
`MIRROR_EGRESS_PROXY_URL=http://egress-proxy:8888` on the scanner and runs
the proxy on `private` + `edge`. The scanner otherwise stays on the
internal-only network. Dynamic inspect without the flag fails closed with
“Dynamic website inspection is disabled on this deployment” — the static
allowlist never substitutes.

### Rollback

Bring the stack up with only `compose.yaml` (no overlay). Registrations in
the `registry` volume are preserved; dynamic inspection then returns the
disabled message above, while fixture/demo and legacy static-approval flows
are unaffected.
