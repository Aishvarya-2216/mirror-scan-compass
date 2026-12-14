# MIRROR Recovery & Rollback

1. **Suspend Private Access**: `sudo tailscale serve reset`
2. **Stop Stack (Preserve Registry Volume)**: `docker compose -f compose.yaml down` (never pass `-v` unless intentionally wiping state).
3. **Rollback to Previous Reviewed Commit**:
   ```sh
   git checkout <PREVIOUS_SHA>
   bash deploy/release.sh <PREVIOUS_SHA>
   ```
4. **Verify**: `docker compose exec -T scanner python - < deploy/check_container.py`
