# ChannelVault roadmap

The next milestone is the first public release. The focus is getting a library running, keeping it recoverable and making playback reliable across different setups.

## Knocked out

These are implemented in this branch. The checklist below tracks what still needs a real deployment test.

- [x] **Channels.** Set quality, download order, start dates and comment indexing per channel. Keep just Shorts or audio and [preview cleanup](docs/channel-policies.md) before removing media.
- [x] **Playlists.** Filter by channel or subscription, hide unwanted lists, queue missing videos and remove an imported playlist without deleting its videos.
- [x] **Playback.** Play, shuffle or listen to a playlist. Resume across gaps. Dismiss a suggestion without losing your position in [Watch history](docs/library.md).
- [x] **Library.** Filter by multiple channels, search indexed captions, jump to a chapter and customize the sidebar.
- [x] **Downloads.** Set an [overnight window](docs/getting-started.md#overnight-downloads), rotate channels, [move items in the queue](docs/channel-order.md) and review job history.
- [x] **Plex.** [Preview and export ordered playlists](docs/plex.md) with exclusions. Schedule [managed playlist pushes](docs/plex.md#scheduled-playlist-push) and independently import playback and ratings for one mapped viewer. Still experimental.
- [x] **Installation.** Generate a private [Compose setup](docs/install.md) with separate passwords and optional media storage on an array. Document [upgrades and recovery](docs/upgrade.md).
- [x] **Restart recovery.** [Resume interrupted queues and playlist scans](docs/channel-order.md#restarting-during-a-download) with the same cache volume. Automated tests cover multiple restarts, stale workers and completed items.
- [x] **Worker lifecycle.** [Graceful shutdown, dependency readiness and abandoned staging cleanup](docs/upgrade.md#shutdown-and-readiness) with an isolated [recovery drill](docs/recovery-drill.md).
- [x] **Monitoring.** See live server load and estimated playback on Overview. Choose [local counters, retention and anonymous exports](docs/monitoring.md).
- [x] **Security and testing.** Add [credential protection](docs/credentials.md), backend and frontend tests, CodeQL, Dependabot, [SonarQube checks and Trivy image scans](docs/release.md#security-snapshot) and installer checks.

## Before the first public release

- [ ] Verify one build against the automated tests and security scans.
- [ ] Install on an empty host. Upgrade a restored copy of an existing library and test recovery.
- [ ] Test playlist selection, audio, resume and missing videos on desktop and mobile.
- [ ] Check account privacy and confirm exactly what cleanup and deletion remove.
- [ ] Restart twice during a real transfer and playlist scan. Verify that both finish without duplicate items and that stopped jobs stay stopped.

The [release checklist](docs/release.md) explains what counts as a pass.

## Next up

- Prioritize automated tests for recovery, media deletion, playback, permissions and the user interface. Meet the 80% new-code coverage gate and work toward 95% overall where practical. Track line and branch gaps without excluding untested production paths.
- Give household members independent watched status and clearer roles.
- Make large histories, playlist filtering and bulk actions easier to manage.
- [ ] Verify managed Plex push against a disposable live playlist, including a delayed scanner match, a manual edit in Plex and an unchanged repeat.

## Later ideas

- [ ] Let playback plugins stream saved videos and ordered playlists to other platforms. Use stable media IDs, authenticated streams with seeking, and per-viewer progress. Respect exclusions and keep storage paths private.

Additional media servers, local imports, podcast feeds, generated captions, recommendations and channel posts are open ideas. No release dates are set.

## What stays under your control

Removing a playlist should never delete the saved videos. A play in Plex should never trigger automatic cleanup. Local ratings stay local unless you explicitly choose to send a rating to YouTube.

[Detailed engineering backlog and test history](docs/engineering.md) · [Suggest an improvement](https://github.com/JasonBaron/channelvault/issues/new/choose)
