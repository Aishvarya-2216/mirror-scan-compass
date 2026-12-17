# Private Azure deployment

Use the existing Ubuntu VM and tailnet. The gateway listens on host loopback
port 3400. Scanner and web ports stay inside Docker. Keep the Azure inbound
network rules private and use Tailscale Serve for HTTPS.

## Release a reviewed commit

Run as `azureuser` in the existing checkout. Docker Engine, Compose v2,
Tailscale and membership in the Docker group are prerequisites. During the
first managed release, record the running image tags and active Compose files
before upgrading. Keep those images and the existing `.env` and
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
`.mirror-release` after the health checks and browser fixture smoke pass.
Later releases can omit the mode argument to reuse that choice. systemd and
operator commands read the same state through `deploy/stack.sh`.
Compose keeps the `mirror_registry` volume across service stops, restarts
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

The dynamic smoke test above checks the authenticated API, metadata rejection
and the proxy's default-deny behavior, with zero traffic to a target website.
From a device on the tailnet, open the Serve URL, sign in and run the reviewed
demonstration. Reboot during a maintenance window and repeat the health and
private HTTPS checks to verify the VM's boot path.

To validate a live site, substitute a target whose owner has explicitly
authorized passive inspection. The smoke creates a registration and revokes it
afterward, retaining its registry record.

```bash
bash deploy/stack.sh exec -T \
  -e CHECK_DYNAMIC_TARGET='<OWNER_AUTHORIZED_URL>' \
  -e CHECK_DYNAMIC_PERMISSION=yes scanner python - < deploy/check_dynamic.py
```

For ownership verification in the UI, select DNS TXT or the HTTPS verification
file and publish the challenge as shown. An unverified registration requires
explicit permission confirmation before each passive inspection. Verified
ownership permits an entry-page inspection and up to two same-origin links in
the same viewport, under one request and byte budget. Layout and script
observations on partially rendered pages are marked as suspected where
appropriate. The screenshot is entry-page evidence.

## Network policy and compatibility

- The scanner checks the registered origin and public A/AAAA answers, then
  pins a public IPv4 address. The proxy accepts an authenticated, expiring grant
  for exactly that origin and pin. DNS-over-HTTPS uses a separate grant for
  the fixed resolver. Proxy connections, transfer sizes and lifetime are bounded.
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
