# Releasing ChannelVault

Keep one checklist in the release PR. Record the source revision, image digest and date for each result. Refresh it when the branch changes. Keep credentials, private scanner addresses and personal stack details out of public evidence.

## 1. Prepare the candidate on develop

- [ ] Start from current `develop`. Review the diff against `main`, including workflows, sample settings and [installation instructions](install.md). Freeze feature work during qualification. An optional RC can hold a fixed revision for longer testing.
- [ ] Run `bash tools/check-installer.sh` and, with the development Python environment and Docker available, `bash tools/check-catalog.sh`. Review the [security findings](security-review.md) and test the two-file quick start on a fresh project with the candidate digest.

### Security snapshot

- [ ] Confirm both Sonar revisions and the CI image label. Record the gates, coverage, new issues and remaining security findings. Investigate High and Blocker issues before approval.
- [ ] Review the Linux AMD64 app report in `trivy-*` and the Redis and Elasticsearch reports in `companion-scans-*` from the same workflow run. Record digests, Critical and High counts, distinct advisories, listed fixes and decisions. Stop for incomplete scans, unresolved Critical findings or High findings in patched Redis. Compare the Redis config ID in `redis-scan-*` with the installed Redis report.

### Installer and recovery

- [ ] Confirm the [publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) passed on the candidate. Require the packaged fresh install, app recreation and both [recovery drills](recovery-drill.md) on the same image. These run on disposable data. Before announcing the release, verify upgrade, restore, rollback and interrupted downloads on a populated disposable copy. Check media, catalog, progress, pending jobs and dependency readiness after each step. Keep existing installations on their current database version until separately tested.

For a batch of reviewed development PRs, preview with `python3 tools/merge_develop.py 101 102` using the actual numbers. Add `--apply` to update and merge each checked revision. Only the owner should authorize `--owner-merge` for an owner-only rule. Use a separate owner-reviewed PR for `main`.

### Verify the quality report

Compare the analyzed revision with the candidate SHA. The Python and lint workflows upload `backend-coverage` (Cobertura XML) and `frontend-coverage` (LCOV). Import both from successful runs for the same commit. Verify that file paths resolve and review the actual gate conditions. The lint workflow also runs headless Chrome against the production frontend with synthetic media. To repeat locally, install Chrome and FFmpeg, then run `cd frontend && npm ci && npm run build && node --test tests/browser/playback.mjs`. This checks native and enhanced controls on reload, selection, close and two tabs. Test real media through the reverse proxy separately.

Review security and high reliability findings before publication. Direct Uvicorn startup defaults to loopback. The startup script defaults to `CV_BIND_HOST=0.0.0.0` inside the container so Docker port forwarding works. The default host binding is loopback. Verify the published address with `docker compose port tubearchivist 8000` and review any shared Docker networks and reverse proxy access separately. Avoid host networking for this configuration.

## 2. Test the release build

1. [ ] **Check all results.** Record commit, image ID and digest. Run lint, backend and frontend tests, production build, CodeQL, Compose checks and an image Trivy scan against that revision. Stop on failing checks, incomplete coverage or unresolved critical findings. Document the disposition of High findings and both Pillow alerts.
2. [ ] **Protect existing libraries.** Test clean startup, upgrade from a restored trial copy and rollback with matching data. Verify migrations, key persistence, notification delivery and cookie access after restart. Preview and apply credential conversion on the copy, then verify a zero-change repeat. Exercise missing or incorrect keys without exposing values.
3. [ ] **Validate playback on desktop and mobile.** Start two different playlists with a shared video. Pause, leave, dismiss with X, reload and resume from Watch history. Confirm the timestamp, one audio source, the correct next saved item across a gap and a clean stop at the end. Test audio-only, shuffle, Start over and Replay. Stop if selection, progress or playback is wrong.
4. [ ] **Verify permissions and deletion boundaries.** With a second account check private history, votes, bookmarks, hidden suggestions and admin-only actions. Verify that removing a playlist leaves all videos intact. Test cleanup only on disposable media and confirm exclusions survive restart.
5. [ ] **Exercise queue recovery.** Require both published-image drills. On a test stack confirm real scheduler timing, provider retries and an interrupted channel discovery. Check order, exclusions, ignored items and no duplicate work. Keep sample IDs and job results with the candidate.

Record each result with the build ID, host, expected and observed behavior and any blocking issue. Stop for data loss, unsafe access, a failed restore or broken core playback.

For a tester report, enable [local performance monitoring](monitoring.md) before reproducing the problem. Review the anonymized JSON before sharing.

## 3. List the limits

- Linux AMD64 and Docker Compose are the first target. Record which storage layouts and browsers actually passed. Check the sample media path separately.
- Keep [Plex](plex.md#trial-checks) opt-in and experimental. The operator reported 11 matched plays, all unrated, and a nine-slot playlist preview. Confirm a zero-change repeat against the same deployment, actual playlist order, exclusions, scheduled imports and vote changes before claiming those tests passed.
- Record the results or limits for casting, SponsorBlock, YouTube ratings and managed credentials. Document the remaining shared account behavior in the [engineering notes](engineering.md#multi-user-support).

## 4. Publish after acceptance

1. The owner merges the tested candidate into `main`. Wait for **all** checks on the merge commit. Verify the new publish run, installer and both recovery drills. Record the main build ID, image ID and digest. Verify `:main` and `:latest` point to that digest. Check that `:redis-latest` and `:redis-<build ID>` match the separate Redis digest. On develop the corresponding tags are `:develop`, `:nightly` and `:redis-nightly`.
2. Download `installer-<build ID>` from that run and unzip into a clean directory. Run `sha256sum -c SHA256SUMS`. Check the app and Redis digests in `tar -xOf channelvault-install.tar.gz channelvault-install/.env.example`. Test the [quick start](install.md#quick-start) with the default tag and verify an anonymous image pull.
3. Create the GitHub release at that exact main commit. Attach `channelvault-install.tar.gz` and `SHA256SUMS`. Include the digest, supported platforms, tested upgrade paths, known limits and security review. Download the public files again and verify their checksum.
4. Verify [issue forms](https://github.com/JasonBaron/channelvault/issues/new/choose) and [private reporting](../SECURITY.md). Retire the first-release tag reminder once verified. Sync `main` back to `develop` via a merge-commit PR. Confirm the release commit is an ancestor of `develop` before resuming development.

## Reading the security report

For a suspected vulnerability, follow the [security policy](../SECURITY.md) and report it privately.

[Dependabot](../.github/dependabot.yml) checks Python, frontend packages, GitHub Actions, Docker and Compose weekly on Mondays. Review the proposed changes and CI results before merging.

The two alerts for [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) share one Pillow 13.0.0 pin. `requirements-dev.txt` includes `backend/requirements.txt`. The December 29, 2026 review recorded no patched version. Check the advisory again at release time. The review found no direct use of the affected `ImageMath` operations in ChannelVault. When a fix is available, update the backend pin and retest both environments.

The workflow scans the local Linux AMD64 image before pushing a versioned tag to GHCR. It verifies the published image against the scanned image ID before moving the branch tag. Review the run summary before deploying.

- Trivy checks OS and Python packages. Missing scan coverage, Critical findings and High findings with a listed fix block publication. The one exception for the pip metadata match requires both runtime checks to verify the affected module is absent. Unpatched High findings still require review.
- The summary compares High and Critical findings with the previous successful push on the same branch when its report is available. The review table groups matching packages by advisory, severity, ecosystem and fix. Read the distinct advisory count alongside the raw package counts. A missing fix still requires review. The raw JSON is kept as a workflow artifact for 30 days.
- For [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf), pip can list setuptools 70.3.0 for a bundled subset. The workflow checks both Python environments for the affected code before reporting that finding separately. The original report stays intact.
