# Releasing ChannelVault

**Public alpha decision pending.** The archive has a mature foundation. The main questions for this release are whether a new operator can install it, upgrade it and recover their data. Freeze new features while testing. Keep private deployment tools and personal stack files out of the release.

## 1. Pick one revision

Start changes from current `develop` and target PRs there. For extra testing, cut an optional RC branch from the reviewed development revision. Promote the tested `develop` or RC through an owner-merged PR to `main`. Only a verified `main` build is the public install target. After verifying the published artifacts, merge `main` back into `develop` through a PR using a merge commit. Check that the release commit is an ancestor of `develop` before starting new work.

For several already-reviewed owner PRs targeting `develop`, preview the sequence with `python3 tools/merge_develop.py 101 102` using the actual PR numbers in order. Add `--apply` to update each branch, wait for checks and merge the pinned revision. Rerun after resolving conflicts or failed checks. The helper skips merged PRs and rejects forks, bots and releases to `main`.

Only the owner should use `--owner-merge` with `--apply`. This explicitly permits GitHub CLI's admin bypass for blocked PRs under the owner-only update rule. It checks the review policy, up-to-date base and CI providers first. GitHub's admin bypass can override other protections too. Review each change before starting. Never run the helper from an untrusted checkout or a CI job.

Run `bash tools/check-catalog.sh` with the development Python environment and Docker available. It exercises catalog restore, failed cutover, migration, alias rollback and write-block recovery on a disposable node. CI includes this exercise in Python coverage.

Check the [automated recovery drill](recovery-drill.md) for the published digest. It runs after publication on both release branches. Keep the results with the release evidence.

**Before announcing the alpha**, record a populated-library upgrade, restore, rollback and interruption of an active download against the same published digest. Use a disposable copy. Check the catalog, media, watch progress and pending jobs after each step. Record shutdown behavior and confirm dependency readiness separately. The current health endpoint only confirms that the web process answers.

Review the changes against `main`. Check the [workflows](../.github/workflows), sample configuration and documentation for private paths and credentials. After review and merge, use the [main publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) for the exact merge commit. Record its commit, build ID, Linux AMD64 image ID and full registry digest. A green image job alone does not establish that other workflows passed.

Download the `installer-<build ID>` artifact from that run and extract the Actions ZIP into a clean directory. Verify `sha256sum -c SHA256SUMS`. Check that `tar -xOf channelvault-install.tar.gz channelvault-install/.env.example` shows the same digest. Test those files unchanged with the [install](install.md) and [upgrade](upgrade.md) guides. If a fix changes the candidate, repeat the checks against the replacement.

### Security snapshot

Reference build [`2f9f63f46b09`](https://github.com/JasonBaron/channelvault/commit/2f9f63f46b091946890b929bb770ce9765c3ab06) was reviewed on December 28, 2026 (UTC). This snapshot applies only to that revision. [PR #2](https://github.com/JasonBaron/channelvault/pull/2) has merged. The subsequent review of `476377a1` reported a failed self-hosted gate with 12 new violations and 53.3% new-code coverage against 80%. Recheck the candidate with matching coverage before release.

| Check | Result and scope | Remaining work |
| --- | --- | --- |
| [SonarQube Cloud](https://sonarcloud.io/dashboard?id=JasonBaron_channelvault&pullRequest=2) | PR gate passed. No High or Blocker findings in the PR analysis. | Recheck changed code at the release commit. |
| Self-hosted SonarQube | Full Phase 3 scan passed with no new violations. No High or Blocker findings. Two Low security findings remain. Coverage was 95.3% on new code and 48.8% overall. | Review container startup privileges and the HTTP fallback. Confirm both coverage reports match the release commit. |
| [Trivy](https://github.com/JasonBaron/channelvault/actions/runs/52220991850) | Linux AMD64 image had 0 Critical and 70 High package matches across 22 CVEs. | Track 69 Debian matches across 21 CVEs with no listed fix. CI found no affected setuptools module in either Python environment for the other match. Keep the raw finding. |
| CodeQL | No new alerts on the PR. | Check the final commit again. |

A passing gate can coexist with open findings. Review each affected package even when the scanner lists no fix. See [report interpretation](#reading-the-security-report) for the separate Pillow alerts and image checks.

Before publishing each candidate, record the following in the PR and release notes.

- [ ] Match both Sonar revisions and the CI image label to the release commit. Link the runs and record the image ID, digest and review date.
- [ ] Record both gates, open security findings by severity, new violations and coverage. Investigate High and Blocker findings before approval.
- [ ] Record Trivy Critical and High package counts, unique CVEs, changes since the previous scan, fix availability and the disposition of each High. Stop for incomplete scans or unresolved Critical findings.
- [ ] Refresh the README snapshot and evidence above for the published image. Keep private scanner URLs and credentials out of public reports.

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
- The summary compares High and Critical findings with the previous successful push on the same branch when its report is available. The review table groups matching packages by advisory, severity, ecosystem and fix. Read the distinct advisory count alongside the raw package counts. A missing fix still requires review. The raw JSON is kept as a workflow artifact for 30 days.
- For [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf), pip can list setuptools 70.3.0 for a bundled subset. The workflow checks both Python environments for the affected code before reporting that finding separately. The original report stays intact.
