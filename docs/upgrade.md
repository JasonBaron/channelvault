# Upgrade and recover ChannelVault

Keep the existing Compose project, services, mounts, networks and credentials. Change only the application image for a routine update. The new installer is for empty libraries.

**Coming from Tube Archivist or an older trial?** Test the exact starting version on an isolated restore first. Do not assume a direct migration works from every release. Keep the running Redis and Elasticsearch versions. Plan database upgrades separately.

## 1. Make recovery possible

- Pause schedules and let active tasks finish. Record the build ID, current image digest and image ID, service names, mount sources and volume names. Save the Compose files, environment, passwords and external keys securely.
- Take an [Elasticsearch snapshot](https://www.elastic.co/docs/deploy-manage/tools/snapshot-and-restore) and keep it off the data volume. A copy of the live data directory is unsafe for recovery.
- Stop the app before copying `/cache`. Include `db.sqlite3`, hidden directories, signing key and [credential key](credentials.md). Preserve `/youtube` and take a matching Redis persistence backup from `/data`. Keep protected copies off the host. Check `PRAGMA integrity_check;` on the restored SQLite copy.
- Restore into an isolated project with separate data paths, no active schedules and no external delivery. Verify login, search and a saved video before testing the update. Never run two instances against the same data.

## 2. Update one service

From the existing installation directory, check `docker compose config --services`. The sample uses `tubearchivist`. Substitute your actual service name if different. Copy the complete `ghcr.io/jasonbaron/channelvault@sha256:…` reference from the chosen [release](https://github.com/JasonBaron/channelvault/releases) into `CHANNELVAULT_IMAGE` in `.env`. Keep `CHANNELVAULT_PULL_POLICY=missing` for a registry image. For older stacks with a literal `image:` line, edit that line instead.

```bash
docker compose config --quiet &&
docker compose pull tubearchivist &&
docker compose up -d --no-deps --wait --wait-timeout 300 tubearchivist &&
docker compose ps
```

These commands assume Redis and Elasticsearch are already running. In Portainer, change the existing stack’s image variable and redeploy that stack. Keep its original variables and paths. For a local image use [switching image sources](image-sources.md).

## 3. Verify before resuming

Check the footer build ID, `/api/health/`, sign-in, saved counts, search, playback position and a queue job. Test the [credential migration preview](credentials.md#existing-installations) on the restored copy before any conversion. Restart and confirm the same results. An upgrade from a password-derived signing key signs users out once and invalidates outstanding reset links. Existing passwords still work.

## If something fails

Stop the application and keep the failing data for diagnosis. Check the project name and mounts first if a library looks empty. Never run `docker compose down -v` as a repair step. Return to the previous image only if its schema and credential formats are compatible. Otherwise restore the matching backup and keys to separate storage with the previous image, verify the restored library, then switch back. An older image cannot decrypt newly protected entries.
