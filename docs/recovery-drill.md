# Release recovery drill

The GHCR workflow runs manual and scheduled drills alongside the packaged installer check on `develop` and `main`. If a check fails, the versioned image remains available for diagnosis and the branch tag stays on the previous build. The baseline is the reviewed main digest in [the workflow](../.github/workflows/channelvault-ghcr.yml). Advance it after qualifying each new release.

For older root-owned installations, the drill prepares only the newly copied cache and media volumes for the candidate app user. It leaves the rollback generation, Redis and Elasticsearch ownership unchanged. See [upgrade permissions](upgrade.md#check-the-application-user).

## Run it locally

Use a Docker engine that can run Linux AMD64 containers, Python 3.10 or newer and enough space for both images, Elasticsearch 9.5.5, Redis 7 and two small libraries. The drill checks for at least 4 GiB free on each Elasticsearch data volume after the pulls. Leave extra room for snapshots and the catalog copy. Check `docker context show` first. Use the complete digest references from the publish summaries. For example, to repeat the PR #30 qualification from main `476377a1` to develop `a85f1226` run this from the repository root.

```bash
python3 -u tools/release_drill.py \
  ghcr.io/jasonbaron/channelvault@sha256:a947c98b8f22411143eb8b7ac01277cd5b3ea76c602b625057ad892f6fc1c1ff \
  ghcr.io/jasonbaron/channelvault@sha256:08e95c8c39c6542ce560d15f59b6d858f5929ed8ded2e69f364a062f04ec5214 \
  --candidate-revision a85f1226e2faf15dfcfe1f2f8195e8c5c35b44ae
```

Repeat with `--scheduled` appended to the same command. The default tests Download now. Both modes require a candidate with the corresponding recovery features.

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
6. Start a solo Celery worker with two manual requests or the overnight scenario below. Use the app startup command and queue, real yt-dlp transfers and a loopback server. Stall after partial bytes hit disk, kill the worker and start another. Check the exact HTTP resume offset, request order, file hashes and drained queues. Start the regular app again and recheck.
7. Use separate admin and viewer sessions to check private history, dismissals, ratings and playlist bookmarks. Confirm the viewer cannot delete a playlist with its videos. Have the admin remove only the playlist and check that the shared video, its file hash and the other playlist survive.
8. Restart the candidate and recheck account isolation, saved position and media. These checks use authenticated test sessions and do not exercise login or browser controls.
9. Restart the baseline against its untouched generation. Confirm the original data and keys. This avoids downgrading a migrated database.

## Overnight scenario

Only the disposable worker sees a simulated clock for download windows. The test saves a 23:00 to 07:00 schedule and dispatches the stored Beat task directly. Redis, Elasticsearch, SQLite and Celery run inside the test network.

1. At 22:59 verify no transfers and unchanged priorities. At 23:00 start the first eligible item. Advance to 07:00 during transfer and require a complete file with the expected hash. Leave the next item pending in order.
2. At midnight in the next window start an automatic-only run. Interrupt the second file before close and restart at 06:59. Check the exact resume offset, manual-only item, ignored item and exclusion.
3. Request discovery twice for one synthetic channel. Return an out-of-order listing with a duplicate. Interrupt after the first persisted playlist and verify the saved cursor before killing the worker. On restart require one listing, one fetch per unique playlist, unchanged member order and correct missing, excluded, ignored and queued states. Recheck after normal app startup.

## Remaining release checks

- Run against the exact final digest. Verify the packaged installer separately.
- Use one real provider on an isolated test stack. The fixture supplies metadata and skips online comments. It cannot validate provider credentials, expiring URLs or segmented streams.
- Observe a real Beat trigger in the configured time zone and check behavior at close. Restart during a long provider transfer and a separate channel discovery. Check exclusions, order and completed items after each restart. The simulated clock cannot prove wall-clock delivery or provider retry behavior.
- Check restored playback and credentials on representative data before claiming a large-library recovery test. The synthetic exercise does not access a personal library.
