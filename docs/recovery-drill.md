# Release recovery drill

The GHCR workflow runs this job after publishing on `develop` and `main`. A failure blocks release sign-off. It does not retract an image or change an installation. The baseline is the reviewed main digest in [the workflow](../.github/workflows/channelvault-ghcr.yml). Advance it after qualifying each new release.

## Run it locally

Use a Docker engine that can run Linux AMD64 containers, Python 3.10 or newer and enough space for both images, Elasticsearch 9.5.5, Redis 7 and two small libraries. The drill checks for at least 4 GiB free on each Elasticsearch data volume after the pulls. Leave extra room for snapshots and the catalog copy. Check `docker context show` first. Use the complete digest references from the publish summaries. For example, to repeat the PR #17 qualification from main `476377a1` to develop `d2143a6a` run this from the repository root.

```bash
python3 -u tools/release_drill.py \
  ghcr.io/jasonbaron/channelvault@sha256:a947c98b8f22411143eb8b7ac01277cd5b3ea76c602b625057ad892f6fc1c1ff \
  ghcr.io/jasonbaron/channelvault@sha256:f83d16cfedbafd80bdfc49c8c8a432031a52b08d92d24ece13aa883120519a1f \
  --candidate-revision d2143a6a05b5705e661d796f01c1cfed110cf961
```

For a candidate with [scheduled restart recovery](https://github.com/JasonBaron/channelvault/pull/14), repeat with `--scheduled` appended to the command. Use the newer candidate digest and revision. The automatic queue must resume both eligible items in order while leaving a third, manual-only item pending. The example candidate predates that feature and only supports the default manual drill.

Expect `Release drill passed` and exit status zero. Keep both digests, revisions and the log with the release evidence. A run uses a random `cv-drill-` prefix, its own internal network, generated credentials and eight new volumes. It exposes no ports and mounts no host directories. Cleanup runs even on a test failure. If the driver itself is killed, inspect the printed project prefix before removing only that run's containers, volumes and network.

## What the drill proves

1. Start the baseline and generate a clip, playlist, account, playback history, Redis progress, credential key, ZIP backup and Elasticsearch snapshot.
2. Stop all services. Clone the disposable volumes with the originals mounted read-only. Start the candidate against the copies and check migrations, SQLite integrity, catalog content, playback position, keys and media hashes. The cold volume copy simulates upgrading the same storage on the same Elasticsearch version. Use [snapshots for recovery](upgrade.md) in a real installation.
3. Reject a missing snapshot. Deliberately change the records and clear a previously encrypted notification before each ZIP and snapshot restore. Verify the original notification can be read after each restore and rollback. Verify an empty media mount cannot clear the index.
4. Check credential migration across an interrupted index rebuild.
   - Seed synthetic legacy cookies, a membership token and an Apprise URL on the restored candidate. Preview conversion, apply once and require a zero-change repeat.
   - Interrupt the rebuild just before alias publication, kill the app and restart all three containers on their original test volumes. Verify reads and writes, retry the rebuild and confirm the encrypted records and temporary cookie expiration survived.
   - Confirm a missing mounted key and an incorrect key prevent conversion without rewriting data. Read the cookies and token through the app and deliver one Apprise message to a loopback receiver. These checks contact no external provider.
5. Leave a tracked staging file behind during the interruption. Verify that startup removes it and preserves the original hash. Pause Redis and Elasticsearch separately. Require HTTP 503 from readiness, continued liveness and recovery after each store resumes. Check the regular candidate exits cleanly within 75 seconds.
6. Start a solo Celery worker with two manual requests. Use the app startup command and queue, real yt-dlp transfers and a loopback server. Stall after partial bytes hit disk, kill the worker and start another. Check the exact HTTP resume offset, request order, file hashes and drained queues. Start the regular app again and recheck.
7. Use separate admin and viewer sessions to check private history, dismissals, ratings and playlist bookmarks. Confirm the viewer cannot delete a playlist with its videos. Have the admin remove only the playlist and check that the shared video, its file hash and the other playlist survive.
8. Restart the candidate and recheck account isolation, saved position and media. These checks use authenticated test sessions and do not exercise login or browser controls.
9. Restart the baseline against its untouched generation. Confirm the original data and keys. This avoids downgrading a migrated database.

## Remaining release checks

- Run against the exact final digest. Verify the packaged installer separately.
- Use one real provider on an isolated test stack. The fixture supplies metadata and skips online comments. It cannot validate provider credentials, expiring URLs or segmented streams.
- With background recovery included, restart during a scheduled transfer and channel playlist discovery. Verify exclusions, order, a closed download window and no repeated completed work. Check a long-running real job separately from the synthetic interruption.
- Check restored playback and credentials on representative data before claiming a large-library recovery test. The synthetic exercise does not access a personal library.
