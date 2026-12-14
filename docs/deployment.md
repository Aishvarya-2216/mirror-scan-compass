# MIRROR Deployment Guide (Azure Ubuntu 24.04)

Target VM: `mirror-server` (`mirror-rg`, India South Central, `Standard_B2als_v2`, 2 vCPU, 4 GB RAM, 30 GiB).

1. **Bootstrap**: `python3 deploy/init.py` (generates `.env` secrets).
2. **Release**: `bash deploy/release.sh <REVIEWED_MAIN_SHA>`.
3. **Private HTTPS**: Run `sudo tailscale up` interactively, then `bash deploy/tailscale-serve.sh`, set `MIRROR_ORIGIN=https://<tailscale-dns>` in `.env`, and re-run `deploy/release.sh`.
4. **Boot Persistence**: Copy `deploy/mirror.service` to `/etc/systemd/system/mirror.service` and run `sudo systemctl enable --now mirror.service`.
5. **Cost Control**: Deallocate the VM when idle (`az vm deallocate -g mirror-rg -n mirror-server`). A stopped VM cannot serve live scans.
