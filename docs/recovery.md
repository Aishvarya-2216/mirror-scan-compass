# Private release recovery

To suspend tailnet access during investigation, run `sudo tailscale serve reset`.
To stop the stack, run `sudo systemctl stop mirror.service`. Stack shutdown
preserves the named registry volume. Use `bash deploy/stack.sh ps` and
`bash deploy/stack.sh logs --tail=80` to inspect the configured release.

## Disable dynamic egress on the current release

```bash
cd /home/azureuser/mirror-scan-compass
bash deploy/release.sh "$(git rev-parse HEAD)" fixtures
bash deploy/stack.sh ps
```

The release removes the unused proxy container and keeps the saved registrations.
Pass `dynamic` again on a reviewed release to re-enable it.

## Restore a previous managed release

Keep the previous commit SHA, release mode and images from the last successful
deployment. On a failed update, the release script tries to restore the saved
SHA and mode using the retained images and the Compose configuration stored
at that commit. To perform a manual rollback, use the
previous reviewed checkout and its chosen mode.

```bash
cd /home/azureuser/mirror-scan-compass
git fetch origin main
git switch --detach <FULL_PREVIOUS_REVIEWED_MAIN_SHA>
bash deploy/release.sh "$(git rev-parse HEAD)" <fixtures_or_dynamic>
sudo install -m 0644 deploy/mirror.service /etc/systemd/system/mirror.service
sudo systemctl daemon-reload
sudo systemctl enable --now mirror.service
bash deploy/stack.sh exec -T scanner python - < deploy/check_container.py
bash deploy/tailscale-serve.sh
```

For rollback to a commit before managed release state existed, use that
checkout's matching Compose files and the previously recorded image tag.
Stop the managed systemd unit while its checkout is still active, then restore
the old unit and runtime setup from the previous release. Keep the same
Compose project name, `.env`, and `mirror_registry` volume.
