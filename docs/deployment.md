# Private Azure deployment

Use the existing Ubuntu VM and tailnet. The gateway listens on host loopback
port 3400. Scanner and web ports stay inside Docker. Keep the Azure inbound
network rules private and use Tailscale Serve for HTTPS.

## Release a reviewed commit

Run as `azureuser` in the existing checkout. Docker Engine, Compose v2,
Tailscale and membership in the Docker group are prerequisites. During the
first managed release, record the running image tags and active Compose files
before upgrading. If a managed release already exists, record its commit and
mode with `cat .mirror-release`. Keep those images and the existing `.env` and
`mirror_registry` volume.

```bash
cd /home/azureuser/mirror-scan-compass
git fetch origin main
git switch --detach <FULL_REVIEWED_MAIN_SHA>

# Create secrets on a new installation. Reuse .env on an existing VM.
test -f .env || python3 deploy/init.py
chmod 600 .env

# If this VM has yet to join the tailnet, run sudo tailscale up first.
bash deploy/tailscale-serve.sh --origin
# Set MIRROR_ORIGIN in .env to the exact HTTPS origin printed above.

# Choose dynamic after review, or fixtures for the base private stack.
bash deploy/release.sh "$(git rev-parse HEAD)" dynamic
sudo install -m 0644 deploy/mirror.service /etc/systemd/system/mirror.service
sudo systemctl daemon-reload
sudo systemctl enable --now mirror.service
bash deploy/tailscale-serve.sh
bash deploy/stack.sh ps
```

The release script stores the full image tag and chosen mode in
`.mirror-release` after health checks and the browser fixture smoke pass.
Dynamic mode also checks that the proxy rejects unsigned requests and the
private scanner can reach the proxy.
Later releases can omit the mode argument to reuse that choice. systemd and
operator commands read the same state through `deploy/stack.sh`. Both use
the persisted `.env` for the gateway origin and service credentials.
The stack reads Compose configuration from the saved commit. Compose keeps
the `mirror_registry` volume across service stops, restarts
and updates. Keep previous images for rollback. On a 4 GB VM, the runtime
targets one live scan at a time and caps the scanner at 1536 MiB and the
optional proxy at 128 MiB. Build during a maintenance window if the host is
already under memory pressure.

## Verify the running release

```bash
sudo systemctl status mirror.service --no-pager
bash deploy/stack.sh exec -T scanner python - < deploy/check_container.py
# Run the following only in dynamic mode.
bash deploy/stack.sh exec -T scanner python - < deploy/check_dynamic.py
sudo tailscale serve status
```

Serve setup refuses an HTTPS endpoint with Funnel enabled. The private gateway
remains bound to loopback and the scanner stays inside Docker.

The dynamic smoke test above checks the authenticated API, metadata rejection
and the proxy's default-deny behavior, with zero traffic to a target website.
From a device on the tailnet, open the Serve URL, sign in and run the reviewed
demonstration. Reboot during a maintenance window and repeat the health and
private HTTPS checks to verify the VM's boot path.

To validate a live site, substitute a target whose owner has explicitly
authorized passive inspection. The smoke creates a registration and revokes it
afterward, retaining its registry record. A successful smoke requires a 2xx
response, a settled render and a screenshot. The command prints sanitized
stage timings.

```bash
bash deploy/stack.sh exec -T \
  -e CHECK_DYNAMIC_TARGET='<OWNER_AUTHORIZED_URL>' \
  -e CHECK_DYNAMIC_PERMISSION=yes scanner python - < deploy/check_dynamic.py
```

For ownership verification in the UI, select DNS TXT or the HTTPS verification
file and publish the challenge as shown. An unverified registration requires
explicit permission confirmation before each passive inspection. The passive
crawl can follow same-origin routes for unverified registrations once
permission is confirmed. Ownership verification is required for reviewed
staging actions. Layout and script
observations on partially rendered pages are marked as suspected where
appropriate. The screenshot is entry-page evidence.

## Network policy and compatibility

- The scanner checks the registered origin and public A/AAAA answers, then
  pins a public IPv4 address. The proxy accepts an authenticated, expiring grant
  for exactly that origin and pin, closes connections at the signed expiry
  and drops the upstream connection when the scanner disconnects. A late
  request can renew the same pin inside the original scan budget.
  DNS-over-HTTPS uses a separate grant for the fixed resolver. Proxy connections, transfer sizes and lifetime are bounded.
- Chromium stays offline. The bounded request handler fetches same-origin
  GET/HEAD resources and strips cookies. Dynamic inspections can explicitly
  approve additional public asset origins for one scan. The gateway shares one internal
  network with the web app, while the proxy uses a separate internal network
  with the scanner namespace. The proxy alone joins the dedicated outbound
  network. Keep the dynamic overlay separate from the legacy static
  `deploy/live.yaml` deployment.
- Dynamic inspection follows up to three same-origin entry redirects. Use the
  final URL for cross-origin redirects or test export. WebSockets, service
  workers, form actions and extra document navigations remain blocked.
  Streamlit evidence is limited to the HTTP shell when it needs a WebSocket.
- Use **Dynamic registration → Approved dependencies** to authorize up to five
  exact HTTPS asset origins for the next inspection. Review the blocked
  resource list to identify which origins are needed. For example, a site using
  Google Fonts may require both `https://fonts.googleapis.com` and
  `https://fonts.gstatic.com`. A public authentication SDK may require the
  site's exact SDK asset origin. The scanner loads public scripts, styles,
  fonts and images only. An asset can follow up to three redirects within
  the approved HTTPS origins. Every hop uses its approved DNS pin, shares
  the scan limits, and remains subject to Chromium's CSP and CORS checks.
  A blocked redirect shows its destination origin for review. MIRROR
  discards URL paths, queries, fragments and credentials from that evidence.
  Session APIs and credential submission remain blocked. Keep the list
  empty for a same-origin inspection.
- The readiness check watches visible loading states and resource activity
  inside a bounded window. The report identifies policy blocks and failed
  resources that can leave rendering incomplete. It records the load event
  separately from visual readiness.
- Cloud releases mount the registry at `/state`. The public GitHub Pages demo
  uses bundled fixtures and works independently of the VM.

See [recovery and rollback](recovery.md).

## Diagnosing dynamic scan deadlines

Each admitted dynamic scan writes one `dynamic_scan_timing` line. It lists
server-defined stages, elapsed milliseconds, milliseconds left for inspection,
and outcomes. It does not record target URLs, registration IDs, tokens,
document content or browser error text. The same timing data is available in
the private report. Check the first timed-out stage before changing a budget.

Run the existing deployment log command to see these lines.

```bash
bash deploy/stack.sh logs --tail=120 scanner
```

A one-page scan starts with a 15-second hard deadline. An explicitly longer
render window adds the difference from 4.5 seconds. A multi-page batch adds
2.5 seconds per additional configured page, and an opt-in accessibility audit
adds four seconds. The maximum is 62 seconds. Keep the scanner's cleanup
reserve inside that deadline. The web request allows five additional seconds
for report delivery, and the private gateway's existing idle timeout covers
that maximum.

Title and links share a single DOM sample. Viewport evidence comes from the
Chromium compositor and does not wait for web fonts. Metadata, viewport capture,
detector signals, and optional axe-core execution divide the remaining page
allocation. Unused time flows to the next stage. The next queued route keeps a
share of the batch, so one slow route cannot consume every remaining visit.

A timeout before initial HTTP evidence is available returns HTTP 504 with
a stage description. After a validated HTTP response reaches the scanner,
it can return HTTP 200 with partial coverage and the evidence collected so
far, even if Chromium does not commit the document. A site that stalls after commit
may have no screenshot. The scanner still closes the browser before releasing
its scan slot.

### Timeout regression comparison

A controlled page displayed an indeterminate progress indicator and then
temporarily stopped responding to browser evaluation. With one page and depth
zero, the baseline `006549e` returned HTTP 200 with a screenshot in 5.14 s.
`afb2448` waited on the progress indicator, then blocked in the title read
for 6.74 s before returning HTTP 504 at 15.11 s. With bounded evidence
operations, the same fixture returned a partial HTTP 200 at 10.67 s with the
HTTP evidence and no screenshot. Chromium close took 181 ms and Playwright
shutdown took 35 ms in that run. These measurements reproduce a regression
mechanism. They do not identify the stage of any earlier Azure request that
predates the instrumentation.

CI exercises the signed Docker dynamic-egress path over TLS with controlled
DNS and authorized page fixtures. The test overlay is confined to CI. Use
the production dynamic smoke command only for targets whose owners have
explicitly approved the scan.

## Azure RunShellScript for a reviewed dynamic release

Use the full SHA of the merged commit after CI and the live compatibility gate pass. The current rollback SHA is `2e9dd5b5bdc0a5513580c1ef5e984605b8496f07`. Run these commands from an Azure CLI session that can invoke Run Command on the VM, with the three environment variables set for the existing resource group, VM and full reviewed release SHA.

```bash
rollback_sha=2e9dd5b5bdc0a5513580c1ef5e984605b8496f07
candidate_sha="${MIRROR_REVIEWED_SHA:?Set the full reviewed main SHA}"
resource_group="${MIRROR_AZURE_RESOURCE_GROUP:?Set the existing resource group}"
vm_name="${MIRROR_AZURE_VM_NAME:?Set the existing VM name}"

mirrorshell() (
  operation=$1
  sha=$2
  case "$operation" in deploy|verify|smoke|rollback) ;; *) exit 2 ;; esac
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || exit 2
  payload=$(mktemp)
  trap 'rm -f -- "$payload"' EXIT
  {
    printf '#!/usr/bin/env bash\nset -- %s %s\n' "$operation" "$sha"
    cat deploy/azure-release.sh
  } > "$payload"
  az vm run-command invoke --resource-group "$resource_group" --name "$vm_name" \
    --command-id RunShellScript --scripts @"$payload"
)

mirrorshell deploy "$candidate_sha"
mirrorshell verify "$candidate_sha"
mirrorshell smoke "$candidate_sha"
```

To roll back and verify the restored SHA, run the following commands with the same VM settings.

```bash
mirrorshell rollback "$rollback_sha"
mirrorshell verify "$rollback_sha"
```

The wrapper uses the owner and supplementary Docker group declared in `mirror.service` for Git and Docker. It requires a clean checkout, checks that the selected SHA is in the history of `main`, and verifies all four running image tags, the private scanner safety checks, systemd and Tailscale Serve. It uses the existing Compose project and the release script's rollback path.

The smoke command checks the same four authorized sites and five entry URLs using the active Azure scanner and the exact origin approvals in the reviewed manifest. It reuses matching active registrations and reports missing registrations as failures, preserving existing registry entries. It saves raw evidence in a private temporary directory owned by the deployment user and reports the live gates in RunShellScript output. It records ordinary scan history and applies the existing scan rate limit.

The compatibility PR has a measured live release hold. Use the full reviewed **merged** SHA only after that hold is cleared. The PR head is an evidence reference until it is reviewed and merged.
