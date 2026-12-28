# Releasing ChannelVault

**Public alpha decision pending.** The archive has a mature foundation. The main questions for this release are whether a new operator can install it, upgrade it and recover their data. Freeze new features while testing. Keep private deployment tools and personal stack files out of the release.

## 1. Pick one revision

A Phase 3 push runs an isolated Linux AMD64 build, a Trivy scan and a clean Compose startup check. The runner checks pending migrations, replaces the app container and verifies that both keys survive. This job does not publish the trial image.

Review the changes against `main`. Check the [workflows](../.github/workflows), sample configuration and documentation for private paths and credentials. After review and merge, use the [main publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) for the exact merge commit. Record its commit, build ID, Linux AMD64 image ID and full registry digest. A green image job alone does not establish that other workflows passed.

Download the `installer-<build ID>` artifact from that run and extract the Actions ZIP into a clean directory. Verify `sha256sum -c SHA256SUMS`. Check that `tar -xOf channelvault-install.tar.gz channelvault-install/.env.example` shows the same digest. Test those files unchanged with the [install](install.md) and [upgrade](upgrade.md) guides. If a fix changes the candidate, repeat the checks against the replacement.

### Verify the quality report

Compare the analyzed revision with the candidate SHA. The Python and lint workflows upload `backend-coverage` (Cobertura XML) and `frontend-coverage` (LCOV). Import both from successful runs for the same commit. Verify that file paths resolve and review the actual gate conditions. The lint workflow also runs headless Chrome against the production frontend with synthetic media. To repeat locally, install Chrome and FFmpeg, then run `cd frontend && npm ci && npm run build && node --test tests/browser/playback.mjs`. This checks native and enhanced controls on reload, selection, close and two tabs. Test real media through the reverse proxy separately.

Review security and high reliability findings before publication. Direct Uvicorn startup defaults to loopback. The image sets `TA_BIND_HOST=0.0.0.0` inside the container so Docker port forwarding works. The default host binding is loopback. Verify the published address with `docker compose port tubearchivist 8000` and review any shared Docker networks and reverse proxy access separately. Avoid host networking for this configuration.

## 2. Test the release build

1. [ ] **Check all results.** Record commit, image ID and digest. Run lint, backend and frontend tests, production build, CodeQL, Compose checks and an image Trivy scan against that revision. Stop on failing checks, incomplete coverage or unresolved critical findings. Document the disposition of High findings and both Pillow alerts.
2. [ ] **Protect existing libraries.** Test clean startup, upgrade from a restored trial copy and rollback with matching data. Verify migrations, key persistence, notification delivery and cookie access after restart. Preview and apply credential conversion on the copy, then verify a zero-change repeat. Exercise missing or incorrect keys without exposing values.
3. [ ] **Validate playback on desktop and mobile.** Start two different playlists with a shared video. Pause, leave, dismiss with X, reload and resume from Watch history. Confirm the timestamp, one audio source, the correct next saved item across a gap and a clean stop at the end. Test audio-only, shuffle, Start over and Replay. Stop if selection, progress or playback is wrong.
4. [ ] **Verify permissions and deletion boundaries.** With a second account check private history, votes, bookmarks, hidden suggestions and admin-only actions. Verify that removing a playlist leaves all videos intact. Test cleanup only on disposable media and confirm exclusions survive restart.
5. [ ] **Exercise queue recovery.** Interrupt one disposable download, restart and complete one scheduled window. Verify priority and order, schedule limits, ignored items, retries and no duplicates. Keep sample IDs and job results with the candidate.

Record each result with the build ID, host, expected and observed behavior and any blocking issue. Stop for data loss, unsafe access, a failed restore or broken core playback.

For a tester report, enable [local performance monitoring](monitoring.md) before reproducing the problem. Review the anonymized JSON before sharing.

## 3. List the limits

- Linux AMD64 and Docker Compose are the first target. Record which storage layouts and browsers actually passed. Check the sample media path separately.
- Keep [Plex](plex.md#trial-checks) opt-in and experimental. The operator reported 11 matched plays, all unrated, and a nine-slot playlist preview. Confirm a zero-change repeat against the same deployment, actual playlist order, exclusions, scheduled imports and vote changes before claiming those tests passed.
- Record the results or limits for casting, SponsorBlock, YouTube ratings and managed credentials. Document the remaining shared account behavior in the [engineering notes](engineering.md#multi-user-support).

## 4. Publish after acceptance

Create a GitHub **pre-release** targeting the tested commit. Attach `channelvault-install.tar.gz` and `SHA256SUMS` from the verified artifact. Include the image digest, build ID, tested platforms, known issues, upgrade precautions and links to the guides at the tagged revision. Re-download both files as a visitor, verify the checksum and check the anonymous image pull. Confirm the [issue forms](https://github.com/JasonBaron/channelvault/issues/new/choose) and [private reporting link](../SECURITY.md).

Pin the welcome post and share the release in [r/ChannelVault](https://www.reddit.com/r/ChannelVault/). Triage installation, recovery and playback failures first. Hold wider outreach until the release links and fresh install work.

## Reading the security report

For a suspected vulnerability, follow the [security policy](../SECURITY.md) and report it privately.

[Dependabot](../.github/dependabot.yml) checks Python, frontend packages, GitHub Actions, Docker and Compose weekly on Mondays. Review the proposed changes and CI results before merging.

The two alerts for [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) share one Pillow 13.0.0 pin. `requirements-dev.txt` includes `backend/requirements.txt`. The December 27, 2026 review recorded no patched version. Check the advisory again at release time. The review found no direct use of the affected `ImageMath` operations in ChannelVault. When a fix is available, update the backend pin and retest both environments.

The workflow scans the local Linux AMD64 image before pushing a versioned tag to GHCR. It verifies the published image against the scanned image ID before moving the branch tag. Review the run summary before deploying.

- Trivy checks OS and Python packages. Missing coverage, Critical findings or a failed setuptools check block publication. High findings remain visible for review.
- The summary compares High and Critical findings with the previous successful push on the same branch when its report is available. The raw JSON is kept as a workflow artifact for 30 days.
- For [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf), pip can list setuptools 70.3.0 for a bundled subset. The workflow checks both Python environments for the affected code before reporting that finding separately. The original report stays intact.
