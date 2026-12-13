# Private Linux stack

This is a reviewable, single-owner configuration. No public listener or automatic deployment is required. The public demo data source is still limited to the built-in reviewed trees. In this stack even the demo requires login. Do not use it as a public multi-user service.

## Run on a private host

Use an isolated Linux VM with Docker Engine 28 or newer, Compose v2.40+, Python 3.12, cgroup v2 and working unprivileged Chromium namespaces. Start with two CPUs and 4 GiB RAM or more for builds. The automated target is Linux x86-64. Other architectures must pass the same smoke tests first. Refuse hosts where the sandbox fails. Keep all inbound application ports closed, allow only private key-based SSH, and disable automatic port publishing in development environments.

From a phone, use your provider's browser terminal to check out a reviewed commit. Save a password manager generated password of at least 24 random ASCII characters. From the checkout run

```sh
python3 deploy/init.py
docker compose build web scanner
docker compose up -d --wait --wait-timeout 150 --no-build --pull never
docker compose ps
docker compose exec -T scanner python - < deploy/check_container.py
```

The first command refuses to overwrite an existing file. It creates mode 0600 `.env` with `MIRROR_OWNER=owner`, a digest of the high-entropy password and separate random `MIRROR_GATEWAY_KEY` and `MIRROR_SERVICE_TOKEN`. Keep Docker access and all secrets private. Rotate credentials by stopping the stack, securely replacing that file and recreating the containers. Basic authentication relies on a private encrypted tunnel and a random password. Close the private browser session to clear cached credentials.

On a phone with an SSH client that supports local forwarding, connect to the same host with a private key, verify its fingerprint and forward local 127.0.0.1 port 3400 to remote 127.0.0.1 port 3400. The equivalent command is `ssh -N -L 127.0.0.1:3400:127.0.0.1:3400 user@host`. Keep that connection open. In the phone browser open **http://127.0.0.1:3400/scan/new**, sign in as **owner**, and try **Run demonstration scan**. This is a loopback address on the phone, never a public HTTP endpoint. For browser-only use, a separately reviewed private HTTPS gateway is required.

## Trust boundaries

* The production Node gateway checks Host, credentials, method and POST origin, limits failures to ten and posts to forty per minute, rejects oversized submissions and discards browser credentials upstream. It is the only published service. TanStack Start checks a separate shared key and its own CSRF protection. Its server functions use a token over a shared network namespace to reach FastAPI at 127.0.0.1:8765. No API or fixture port is published.
* Cloud mode refuses generic scan, simulation, crawl and regression routes. The same worker serializes all browser work. Each inspection gets a fresh non-root sandboxed Chromium process and offline context. The browser receives no service secrets. The scanner container has a read-only image, a 256 MiB temporary directory, a 256 MiB shared-memory ceiling, 192 processes, 1.5 CPUs and 1536 MiB total. Each Node service gets half a CPU and 384 MiB. Containers have init, health probes and a 30 second stop window. Stop accepting work before upgrades.
* The application permits only same-origin GET/HEAD via a certificate-checked IP-pinned connection with original hostname and no cookies. The passive deadline is 15 seconds, including DNS and cleanup. Limits are 5 starts per minute, 40 HTTP attempts, 2 MiB per body and 8 MiB cumulative. Service workers, downloads, additional documents, frames, third-party origins, redirects, non-identity compression, WebSockets and writes are blocked. Untrusted scripts still execute. Even a GET can have side effects on a poorly designed site. Review the page and its resources before approval.
* The passive inspector now observes for up to three seconds after load, within its 15-second deadline. It cannot prove hydration completed. Static pages with local assets are the best fit. React, Next.js and other SPAs can be incomplete, particularly with asset CDNs, large bundles, authentication or API calls. Streamlit's live session needs a WebSocket, so an HTTP shell cannot establish that its UI works. Policy limitations downgrade findings to suspected. Evidence is private and transient. Screenshots and JavaScript messages can include sensitive information even after redacting resource URL queries. Do not record or forward them casually.

## Approval procedure

1. Choose **Live scan**, enter a bare HTTPS origin, then **Add website**. Registration makes no DNS request. Send its new review ID and proof of control or written permission to a trusted administrator over a private channel.
2. The administrator independently verifies control, exact root, same-origin resources, passive scope, approved public IPv4 destination, review reference and expiration. Record the evidence outside the app. Refuse unsafe, shared or ambiguous scope. Allow one site at a time on the dedicated live bridge. The operator mounts only the decision in `deploy/approval/grants.json`. Replace this expired illustration with the actual ID and a real future UTC expiry only after review.

```json
[{"owner":"owner","id":"0123456789abcdef0123456789abcdef","origin":"https://project.example","scope":"passive-root","reference":"review-42","expires_at":"2020-01-01T00:00:00Z"}]
```

3. Keep the directory administrator-owned, readable by UID 10001 and mounted read-only. Save via atomic rename. Validate all A records independently. The first one must match the firewall pin. Stop the stack with `docker compose down` before changing network policy. The registry survives in a named volume.
4. **Only on a dedicated, reviewed host** with the Docker iptables backend, run `sudo bash deploy/egress.sh "$PIN"` for the approved IPv4 address. This creates an empty IPv4-only bridge and adds rules scoped to that bridge, dropping host access and all forwarding except TCP 443 to the reviewed address. Verify rule order in INPUT, FORWARD and DOCKER-USER, host DNS policy and provider firewall independently. Restrict Docker's DNS resolver to a trusted resolver. Never attach a container before these checks. Do not expose this network to other workloads. The script intentionally rejects existing bridges and stale rules. Remove the empty bridge and only its three interface-specific rules before changing the pin. After a firewall reload, daemon restart or reboot, stop work and re-establish and verify the restrictions before restart.
5. Set `MIRROR_ALLOWED_ORIGINS` to the reviewed origin and `MIRROR_EGRESS_IPV4` to the same single address in the private environment. Run `docker compose -f compose.yaml -f deploy/live.yaml up -d --no-build --pull never --wait`. Without the overlay, the scanner has no external route. Refresh the list, select the approved entry and inspect its homepage. Reads of the grants fail closed. Approval is checked again after DNS and before returning evidence. **Revoke approval** removes the entry. Re-registering needs a new decision. Stop the scanner for an emergency cutoff because revocation cannot undo requests already in flight.

## Optional external validation

The manual **Reviewed passive homepage** action is independent of normal CI. Do not dispatch until deployment, consent and review are confirmed. Protect the GitHub environment **approved-passive** with required independent reviewers, no self-approval, and deployment only from protected main. If unavailable, leave it unconfigured. Never use repository-wide secrets for this.

An administrator sets the environment secret **PASSIVE_REVIEW_JSON** with fields `url` (exactly `https://braindrainn.streamlit.app/`), `scope` (`passive-root`), `reference`, `ipv4` (one reviewed public A record) and `expires_at` (ISO UTC). **REPORT_RECIPIENT_PEM** holds only the recipient's public RSA certificate. Retain the private key off GitHub. Dispatch from main only, type the same URL, confirm explicit permission and request independent review. The job checks the exact scope again, installs a firewall on the disposable runner, and pipes a single report into authenticated CMS encryption. No report is printed. Download the one-day artifact privately and decrypt on a trusted device with `openssl cms -decrypt -binary -inform DER -in report.cms -recip recipient.pem -inkey recipient.key -out report.json`. Protect or delete this plaintext. A successful job may record an incomplete run. Check the JSON before drawing any conclusions. This one-shot check cannot validate a deployed UI.

## Hosting shortlist

[Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) offers the most control over the network and sandbox if capacity is available. Its Ampere allowance is 1,500 OCPU-hours and 9,000 GB-hours monthly. Test ARM64 compatibility before selecting it. The 1 GiB micro machines are too small for this configuration. [Free Render](https://render.com/docs/free) sleeps on idle and lacks persistent disks. [Cloud Run](https://cloud.google.com/run/pricing) usage allowances do not cap charges or provide this host firewall. No account, capacity or successful installation is assumed.
