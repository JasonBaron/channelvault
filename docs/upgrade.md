# Upgrade and recover ChannelVault

Keep the existing Compose project, services, mounts, networks and credentials. Change only the application image for a routine update. The new installer is for empty libraries.

**Coming from Tube Archivist or an older trial?** Test the exact starting version on an isolated restore first. Do not assume a direct migration works from every release. Keep the running Redis and Elasticsearch versions. Plan database upgrades separately.

## Check for a build

Open **Settings → Application → ChannelVault updates**. Automatic follows the channel baked into the image. Release images (`:latest`) and local builds default to `main`. Development images (`:nightly`) follow `develop`. Pick a different channel to compare builds, or select **Off** to stop checks. The setting applies to the whole server.

**Check now** and the scheduled version check read public GitHub metadata for the selected branch. The check sends no library details or credentials. Results expire after 36 hours. A build is available when its ID differs from the installed build and GitHub reports successful tests, lint, security and publication on that branch tip, including both recovery drills. A different channel can offer an older build. Review the linked run and release notes before switching.

The check does not deploy images or verify your private SonarQube gate, backups or worker state. Follow the upgrade procedure below when you are ready.

## Shutdown and readiness

For an existing Compose or Portainer stack, set or update `stop_grace_period: 75s` to the **app service**, alongside `image` and `restart`. Keep its current service name, networks and volumes. For a manual stop use `docker stop -t 75 <app-container>`. The first redeploy still stops the previous image using its previous timeout.

Once startup completes, the supervisor sends TERM to the scheduler, web server and Celery worker parent on shutdown. It allows 45 seconds for current work, then requests a cold worker stop. After another 10 seconds it kills remaining parents. A forced shutdown returns a failure status. Long jobs may still need restart recovery. Avoid interrupting migrations and restores.

- `/api/health/` checks web liveness and remains available on earlier images.
- `/api/ready/` returns HTTP 200 when the database, Redis, video catalog, cache, media directory, worker and scheduler pass. HTTP 503 identifies failed checks with false values. Allow 30 seconds for heartbeats. This does not verify library contents or individual files.
- Use readiness for traffic routing or deployment verification. Restarting the app repeatedly during a store outage can interrupt unrelated work.

On startup the app checks locked staging records in the cache. It can reclaim interrupted archive copies, metadata edits, converted imports, audio exports and trial clips. It skips active records, mismatched identities and unexpected contents. Older unregistered files need manual review. Download resume files follow [queue recovery](channel-order.md#restarting-during-a-download) separately.

## 1. Make recovery possible

- Pause schedules and let active tasks finish. Record the build ID, current image digest and image ID, service names, mount sources and volume names. Save the Compose files, environment, passwords and external keys securely.
- Take an [Elasticsearch snapshot](https://www.elastic.co/docs/deploy-manage/tools/snapshot-and-restore) and keep it off the data volume. A copy of the live data directory is unsafe for recovery.
- Stop the app before copying `/cache`. Include `db.sqlite3`, hidden directories, signing key and [credential key](credentials.md). Preserve `/youtube` and take a matching Redis persistence backup from `/data`. Keep protected copies off the host. Check `PRAGMA integrity_check;` on the restored SQLite copy.
- Restore into an isolated project with separate data paths, no active schedules and no external delivery. Verify login, search and a saved video before testing the update. Never run two instances against the same data.

### Check the application user

New images default to UID and GID `1000:1000`. Keep your existing non-root `user:` override if it already owns the files. Check `id` inside the current container before upgrading. Verify the app user can write the cache and media, read mounted secrets and owns the private signing and credential keys.

If the old app ran as root, stop here and prepare a separate restore first. On that copy, give **only the app’s private cache and dedicated media** to the target app user. Keep key permissions private and test startup, login, stored credentials and playback. Never recursively change ownership of a shared library, Redis or Elasticsearch. The app does not change existing mount ownership at startup. Keep the original data for rollback.

## 2. Update one service

From the existing installation directory, check `docker compose config --services`. The file-based installer uses `tubearchivist`. For the two-file quick start set `CHANNELVAULT_IMAGE` in `.env` and use `channelvault` in both commands below. For any other stack, substitute its actual service name. For the file-based installer, copy the complete `ghcr.io/jasonbaron/channelvault@sha256:…` reference from the chosen [release](https://github.com/JasonBaron/channelvault/releases) into `CHANNELVAULT_IMAGE` in `.env`. Keep `CHANNELVAULT_PULL_POLICY=missing` for a registry image. For older stacks with a literal `image:` line, edit that line instead.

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

## Catalog maintenance

Use **Settings > Actions > Rescan filesystem** to preview new and missing videos. The job checks again before importing. Rescans keep missing records and skip ambiguous duplicate IDs, moved IDs and symlinks. If the counts look wrong, check the mount. Removing an entry is a separate, deliberate action.

For a restore, stop other writers first. Changes made after the backup can disappear from the active catalog. ZIP restore replaces only indexes represented by records in the file. Check **Jobs** for completion. Snapshot restore requires a successful snapshot containing every application index. If the browser times out, check the catalog and server logs before retrying.

Allow space for the live indexes, staged replacements and a safety copy of any original unversioned index. A migration briefly blocks writes while copying. Logs identify retained generations by physical index name. Failed attempts can also leave staging indexes. Verify the active aliases, counts, search results and an independent backup before considering cleanup. Never delete indexes by wildcard. These operations cover Elasticsearch only. Keep matching media, cache, keys and Redis backups.

Optional metadata embedding needs free space for a second copy of each MP4 being processed. A killed process may leave a hidden `.cv-embed-*.part` file beside the original. Check that no job is using it before removing it.

### Startup reports a missing live alias

If a catalog name such as `ta_video` is missing but versioned indexes remain, startup stops before creating blank indexes. Keep writers stopped. Verify the Elasticsearch cluster and mounts, then check the retained versions against the last known good counts, sample IDs and backup. An interrupted copy can be incomplete and version numbers do not imply creation order. Restore a verified backup in isolation if you cannot establish which generation is complete. Once the correct alias has been recovered, restart and repeat the checks above.

### Pausing scheduled snapshots

Turning off **Settings > Application > Schedule daily index snapshots** stops the automatic policy and keeps saved snapshots on disk. Turn the schedule back on to browse them in Settings. Normal retention applies again when the policy resumes. Older builds with the **Enable Index Snapshot** label delete saved snapshots when disabled. Keep that setting on until you have upgraded.
