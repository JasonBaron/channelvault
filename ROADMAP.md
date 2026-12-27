# ChannelVault roadmap

Start with a question most people have when they subscribe to a channel. **Which uploads do I want, and how much of the channel do I want to keep?**

Checked items describe the indicated branch or candidate. Test the channel policies on a sample library before promoting the branch. The remaining ideas have no release dates.

## Tube Archivist compatibility

ChannelVault owns the interface, task descriptions and help. Keep upstream credits and links to the original project in About. Label optional third-party integrations clearly. Preserve existing API routes, task identifiers, configuration keys, media paths and index mappings while the two projects share these workflows.

- [x] Replace upstream instructions for YouTube access, channel playlist indexing, imports, filesystem rescans and advanced search with help inside ChannelVault. Keep the optional PO provider and cookie API.
- [ ] Before replacing the pinned BGUtil plugin, compare it with the maintained provider release using the bundled yt-dlp version. Test an empty provider setting, a configured service, a failed service and both signed-in and anonymous sessions.
- [ ] Verify the Tube Archivist Companion cookie workflow and existing client integrations on an isolated instance. Test upgrades with a restored library and document any limits before claiming compatibility. Use separate data copies for rollback tests.

## UI and workflow continuity

This milestone has its own phase numbers, independent of the playback and catalog work below. Preserve existing settings, saved files and URLs as each workflow moves.

### UI Phase 1. Shared layout, navigation and activity

- [x] Use Library spacing, typography and content width on the main pages. Replace the large plus icons with labeled channel and playlist actions. Keep the controls usable on mobile and with the sidebar collapsed.
- [x] Make Overview the default landing page. Keep Library directly accessible and let each user choose Library as their start page on this browser. Keep Scheduling under Settings and retain old overview and history links.
- [x] Put live activity in the sidebar and mobile header. Keep background updates from pushing browsing and settings pages down. Show download details on Downloads and for the matching run in Jobs. Link task status to the corresponding log for admins.
- [ ] Check the shared layout on the trial deployment with a long download, a simultaneous reindex, different themes and both admin and viewer accounts. Finish aligning filters, view selectors, confirmation dialogs and destructive actions across workflows.

### UI Phase 2. Channels, selective downloads and retention

**Implementation complete on the Phase 2 branch. Trial acceptance pending.** The [showcase](SHOWCASE.MD) uses sample data. The separate timeline preview milestone below has its own checks.

- [x] Show saved counts, indexed size and last download on Channels. Include pending and ignored counts for admins. Preserve known subscriber totals on refresh when YouTube omits the count.
- [x] Add an inclusive publication cutoff to [channel profiles and overrides](docs/channel-policies.md). Use the same date rules for preview and channel subscription scans.
- [x] Keep [Download now](docs/channel-order.md#restarting-during-a-download) and **Up next** across restarts. Let admins reorder waiting videos or remove a selection from **Up next** while keeping it in the regular queue.
- [x] Give every eligible video in a subscribed playlist **High** download priority, including existing pending items and future additions, regardless of how they entered the queue. Apply this per video, leave unrelated uploads at their channel priority and keep **Download now** first. Respect download windows, limits, ignored items and deletion exclusions. Avoid duplicates across playlists. Restore the usual priority when the last subscribed playlist containing the video no longer applies.
- [x] Add a [channel inventory and download coverage report](docs/channel-policies.md#channel-inventory). Scan beyond subscription depth, check indexed files and distinguish pending, ignored, excluded, missing and unqueued uploads. Withhold percentages on partial scans.
- [x] Preview the newest eligible uploads once and queue selected titles. Apply separate per-scan and saved-video limits. Pending items reserve space. Pause at capacity without evicting files.
- [x] Default intentional library deletions to **Do not download again**. Store provider and video ID in SQLite, enforce exclusions during queueing and before transfer, and allow explicit restoration from About or Settings.
- [x] Add [Follow only future uploads](docs/channel-policies.md#follow-only-future-uploads) to individual channel policies. Keep its start time across profile changes and use it for scans and previews.
- [x] Combine profiles, quality, audio, retention, scan depth and download rules in [Channel settings](docs/channel-policies.md#try-a-profile). Preview draft scan depths and filters. Inherit global SponsorBlock settings unless overridden. Keep individual archive protection and manage bulk protection and profile assignment in Settings.
- [x] Explain [profile suggestions](docs/channel-policies.md#review-a-profile-suggestion) when subscribing or editing a channel. Keep overrides in the suggested draft and require an explicit save.
- [x] On channel detail pages, open the creator’s YouTube channel in a new tab from either the avatar or channel name. Keep library navigation internal elsewhere.
- [x] Check [subscriber counts](docs/library.md#subscriber-counts) against the matching public channel header when the extractor omits them. Distinguish verified zero, unknown and last known. Preserve the original observation date when available.
- [x] Show direct HTTPS store, merch, Patreon, membership and other recognized support links from channel descriptions beside the channel name. Show the destination host and keep referral parameters.
- [x] Include matching YouTube Store tabs and recognized creator links from the public header. Never construct a storefront from the channel name.

#### Trial deployment checks

Local checks covered a 500-upload selection, two simulated 5,000-upload inventories, playlist priority with rotation on and off, queue recovery after restarting the application process and deletion exclusions after copying indexes. The isolated trial used Elasticsearch 9.5.5, Redis and a temporary library. Browser checks used sample API responses. A live transfer through a deployment still needs verification.

- [ ] Verify [playlist priority](docs/channel-order.md#subscribed-playlist-priority) on a trial queue with rotation on and off. Check an existing pending video, a new addition, an unrelated upload and two overlapping subscriptions.
- [ ] Verify the edited **Up next** order across a deployment. Check that a removed selection stays pending at regular priority and that an interrupted request runs again without creating a duplicate.
- [ ] Verify a large inventory against the trial library. Compare a channel with a shallow scan limit and an unsubscribed channel. Confirm queue counts and subscriptions stay unchanged.
- [ ] Run the [selective download deployment checks](docs/channel-policies.md#deployment-checks) on a capped gaming channel, a channel with a date cutoff and a playlist containing a deleted video. Verify restart and index rebuild on a test copy.
- [ ] Verify future-only discovery on a subscribed trial channel. Compare a same-day upload from before activation with a later upload. Confirm the saved start time survives a restart.
- [ ] Verify the unified editor on a trial channel. Preview a draft, reload saved settings, test SponsorBlock inheritance and check that bulk protection preserves assigned profiles and overrides. Try a profile suggestion with an existing override. Cancel, then save and reload to compare the results.
- [ ] Reindex Many A True Nerd and a channel with a Store tab on the trial library. Compare the public header, indexed subscriber count, API response and channel page. Check the link destination and observation date.

### UI Phase 3. Playlists and synchronization

- [x] Filter [playlists](docs/channel-policies.md#playlist-discovery) by subscription status and one or more channels across the full index. Search by name or channel ID. Preserve selection through pagination and reload. Use consistent thumbnail dimensions in compact rows.
- [x] [Hide imported playlists](docs/channel-policies.md#hide-or-delete-imported-playlists) individually or by channel for your account. Include future discoveries and restore each rule independently. Hiding leaves subscriptions and downloads unchanged.
- [x] Let admins preview and remove an imported playlist from the shared catalog and end its subscription while preserving videos, queued downloads and other playlists. Scanning can rediscover it.
- [ ] Check hide, restore and deletion on the trial deployment. Include a second account, overlapping rules, a playlist with missing videos and a video shared by two playlists.
- [ ] Add optional tag, age and size filters. Distinguish the playlist date from the last local refresh, and saved media size from the number of entries.

- [x] Show playlist publication and YouTube update dates separately from the local refresh. Label the date range of saved videos when the publication date is unavailable.

- [x] Let admins scan a channel’s playlists on demand, including playlists with no saved videos. Default the channel tab to All available and the sidebar to Subscribed. Keep subscription filters independent and show scan progress in Activity.

- [x] Play or shuffle saved playlist entries across pages. Show watched toggles in tables, lists and grids. Offer **Download now** or the regular queue for individual missing entries.
- [ ] Verify sequential playback and shuffle in the deployed browsers. Test both single-video actions with a partially saved playlist and an active download.
- [x] Combine playlist playback, order, watched state, reindex options and management controls. Separate missing and saved selections. Add scoped bulk actions to channels, inventory, playlists, saved videos and downloads.
- [x] Play selected saved videos in playlist order. Keep one Reindex dialog and preserve missing-video selections when subscriptions change.
- [x] Move individual and selected downloads up, down, to the top or to the bottom in Up next and the scheduled queue.
- [x] Persist [scheduled moves](docs/channel-order.md#move-scheduled-downloads) independently of Up next. Keep automatic rotation between First and Last.
- [ ] Check scheduled moves on a trial queue with a closed channel, a restart and an active transfer. Verify both ends of the queue and restoration to automatic order.
- [x] Add **Download missing** to individual YouTube playlists. Check the full indexed playlist against the library, queue and deletion exclusions. Submit one regular queue job without changing the subscription.
- [ ] Evaluate automatic playlist discovery for new channels. Measure scan cost on large channels and keep automatic checks separate from downloads and subscriptions. Coordinate with playback and library architecture Phase 6.
- [x] Open playlists from the whole card. Show downloaded, watched and unwatched counts. Start at the selected video. Verify local files and offer browser preferences for missing titles.
- [ ] Validate switching playlists and tabs in deployed browsers. Check audio stops and delayed playback waits for the selected download.
- [x] Add per-account [playlist resume and Listen all](docs/library.md#resume-a-playlist). Explain Subscribe in Playlist details.
- [ ] Verify resume across devices and audio-only playlist transitions on the trial stack.
- [ ] Preserve playlist order, membership and exclusions in plugin sync.

- [x] Compact [video actions](docs/library.md#video-actions), choose icons or labels, refresh details or comments separately and save personal ratings. Add optional explicit YouTube rating submission and Listen for supported audio tracks.
- [ ] Verify Google authorization with a configured account and test Listen in deployed browsers. Check long files, audio formats, chapter jumps and switching back during playlist playback.
- [ ] Evaluate personal ratings as an optional input to recommendations.

### UI Phase 4. Downloads and Jobs

- [x] Link the title and channel directly in **Up next**. Open pending videos on YouTube and use the local channel page when indexed. Keep the expansion control for queue actions.

- [ ] Link Queue, Download history and Jobs as tabs while keeping Jobs independently available for all tasks. Show the next opening in local schedule time. Display scan scope, cost, last results and a direct run link.
- [ ] Add searchable channel ordering and drag or keyboard reordering for individual videos. Separate Skip this turn from persistent Ignore.
- [ ] Offer an explicit **Run queue now** outside the window, with optional temporary bandwidth and duration limits. Preview scope and expiry, preserve the single-video action, restore normal limits on stop or expiry and keep the saved schedule unchanged. Honor exclusions and source verification pauses.

### UI Phase 5. Settings and administration

- [ ] Group settings by account, users and authentication, downloads, channels and profiles, storage and retention, scheduling, notifications, integrations, maintenance and advanced options. Keep routine actions compact and separate destructive operations.
- [ ] Add Run now to supported tasks with duplicate-run protection and job links. Manage Apprise destinations, enablement and test notifications separately from schedules.
- [ ] Add native account, password, role and user management. Support optional external authentication including a tested TinyAuth proxy configuration. Retain Django administration as an advanced fallback.

### UI Phase 6. Overview, search and recommendations

- [ ] Extend Overview with recent downloads, active jobs, storage, failures and upcoming tasks. Add sidebar search with inline video, channel and playlist matches and a link to full search. Continue improving spoken-word search and profile recommendations.


## Playback and library architecture

### Phase 1. Player and metadata candidate

- [x] Adapt the [Tube Archivist player](https://github.com/tubearchivist/tubearchivist/commit/40549d39) and [chapter support](https://github.com/tubearchivist/tubearchivist/commit/a912e589). Load enhanced controls on demand. Allow browser controls under Settings > User. Keep the chapter menu available in either mode when actual cues exist.
- [x] Keep fractional times when indexing, restoring embedded metadata and returning video details. Preserve existing chapters during partial refreshes. Older items without cues still play. No automatic library backfill.
- [x] Handle missing channel tabs in subscription scans and policy previews. Respect an explicit empty list and disabled content types. Update downloader and notification dependencies.
- [ ] Investigate intermittent same-tab audio continuing at the original position after a seek and pause. Test chapter jumps, scrubbing and timestamp links with both players. Check that pausing stops all playback and leaving the page stops the previous element. The working HAR and isolated browser checks did not reproduce the failure.
- [ ] Test a fresh image and a restored v0.6.1 index before promotion. Verify playback, seeking, resume, casting, shortcuts, subtitles, SponsorBlock, playlist advance, vertical clips and audio-only files on desktop and mobile. Confirm notification delivery and the installed yt-dlp version after startup.
- [ ] Offer a missing-only chapter scan. Prefer local metadata or embedded chapters, then allow selective provider refresh. Show which files were checked and avoid downloading media again.

### Phase 2. Timeline previews

- [x] Add optional hover and scrub previews to the player. Generate JPEG tiles and WebVTT timing files in Media Processing with manual and overnight controls. Playback should never wait for FFmpeg.
- [x] Run one CPU job after eligible trials. Cache completed sets by local source revision and recipe, check access to both files and cap published sets at 256 MiB. See [Media Processing](docs/media-processing.md).
- [ ] Verify long recordings, fresh downloads, changed originals and two concurrent viewers on the server. Add workspace isolation when multi-tenant storage lands.

### Phase 3. Safe indexing and a persistent catalog

- [ ] Check the expected storage identity and scan completeness before reconciliation. Treat offline roots and unreadable folders as unavailable. Flag missing copies for review. Never delete media, history or metadata solely because a scan could not see a file.
- [ ] Compare a read-only catalog against the existing library before switching reads. Record stable item IDs, provider and source IDs, original and derived assets, locations, checksums, stream details and processing history. Preserve existing paths, API IDs and playlists.
- [ ] Record changes on ingest, processing and moves. Reconcile external changes in bounded batches with per-root checkpoints. Measure bytes read, index writes and elapsed time. A repeat scan of unchanged data should create zero records, jobs or deletions.
- [ ] Make Elasticsearch rebuildable from the catalog. Prove recovery on a small copy, reconcile discrepancies and test rollback before changing the authoritative data source.

### Phase 4. Storage locations

- [ ] Resolve current /youtube paths first. Pilot a second read-only NAS or mergerfs root, then evaluate S3-compatible storage including MinIO. Support separate cache, processing, audio and archive destinations, free-space limits, placement rules and read-only access.
- [ ] Verify byte-range seeking, stable playback URLs and media-server paths. Copy, verify and switch references before offering cleanup. Keep other copies usable when one location is down.

### Phase 5. Libraries and access

- [ ] Give existing installations one default workspace and library. Scope new records from the start. Retain Django login and plan roles for administrator, workspace owner, library manager, contributor and viewer.
- [ ] Separate personal watched status and resume positions from shared media. Preview any import of legacy watched flags. Keep per-user activity independent from automatic retention.

### Phase 6. Channel playlists, local imports and additional providers

- [ ] **Preview channel playlist imports.** Show counts and expected changes before a bulk import. Keep metadata discovery, downloading missing videos and following future additions separate.
- [ ] Preserve playlist order, repeat positions, inaccessible placeholders and membership across playlists. Match saved and queued items by provider and ID. Show the effect of channel rules and download windows before queuing. Repeating an import should add no duplicate downloads. Never remove a saved file when a creator removes it from a playlist.
- [ ] Support local files without moving them. Define provider capabilities for discovery, metadata, playlist import and authorized downloads. Start the second remote adapter with podcast RSS and feed-scoped IDs. Keep audio artwork and chapters usable with Audiobookshelf.

### Phase 7. Tenant isolation and authentication

- [ ] Evaluate optional PostgreSQL and row-level security for shared hosting. Keep a simple single-workspace installation. Add OIDC connections for Authentik, Authelia and Entra ID with explicit membership mapping.
- [ ] Check workspace and library permissions for search, direct IDs, streams, thumbnails, captions, background jobs, exports, credentials, metrics, storage and caches. Test overlapping source IDs, revoked sessions and stale jobs. Keep unrelated tenants on separate installations until isolation is verified.

## Already on the sidebar branch

- [x] [Media processing](docs/media-processing.md) with an admin trial queue, overnight windows, device selection and profile suggestions from local metadata and a historical YouTube catalog.
- [x] Midnight theme, sidebar navigation, layout choices, channel cards and compact lists.
- [x] Library search with filters, exact phrases, indexed captions and timestamp links. Confirm bulk video deletion.
- [x] Quality presets, custom yt-dlp expressions, per-channel format overrides and AAC audio-only downloads. Export compatible audio from a saved video.
- [x] Separate subscription scan sizes for videos, Shorts and streams, plus channel overrides for watched-video cleanup, playlist indexing and SponsorBlock.
- [x] Two-sample speed test, percentage limits, queue filters, retries, daily download windows, persistent attempts and overnight results.
- [x] Built-in library metrics, duplicate scans by size and SHA-256, and small in-memory compression samples.
- [x] Optional MP4 metadata and artwork embedding. GHCR builds, image identification and Trivy reporting.

## Channel policies and retention

See [Channel profiles and archive protection](docs/channel-policies.md) for setup and rollback.

- [x] Create, edit, duplicate and reset reusable profiles. Assign them individually or in batches. Preserve original settings and allow channel overrides.
- [x] Filter channel subscription scans by age, newest count, video type, duration, title, indexed playlists, local watched status and known membership restrictions. Preview uploads and select quality or audio formats.
- [x] Offer manual imports, global scheduling and narrower channel windows. Gaming starts with the last 30 days of uploads, a 90-day retention review and up to 1080p.
- [x] Start general retention at Keep everything. Review by age, watched date, count or size. Protect channels from automatic watched cleanup individually or in bulk.

### Next checks and improvements

- [x] Set [comment indexing](docs/channel-policies.md#channel-comments) per channel. Inherit global settings, disable indexing or set a custom limit. Preview and confirm an administrator purge of indexed comments separately.
- [ ] Verify comment settings on a trial channel with indexed comments. Compare a second channel, reindex with **Off**, cancel a preview, then test a confirmed purge on disposable data and recheck after restart.
- [x] Add **Shorts only** and **Audio only** shortcuts to channel settings. Keep existing media cleanup separate from future transfers.
- [x] Preview selected files by upload type, saved format, age, newest count and watched state. Estimate allocated space, respect archive protection and confirm deletion with durable exclusions.
- [ ] Test both shortcuts on a disposable trial channel. Check the selected files and actual recovered space after a small cleanup and verify exclusions after restart.
- [ ] Add an explicit conversion workflow that verifies the audio before offering removal of an original video.

- [ ] Run the acceptance test below with a real library. Verify existing overrides, overnight results, archive protection and daylight saving transitions.
- [ ] Track the last successful subscription scan separately from the inventory report. Handle premieres, featured uploads and upcoming events.
- [ ] Show matched rules, estimated bytes and access problems. Distinguish missing sign-in, expired sessions, missing entitlement, private, unavailable and temporary failures.
- [ ] Offer explicit ignore for watched items separately from skipping. Offer both video and audio together, with fallback controls.
- [ ] Preview bulk changes, next opening times and schedule conflicts. Add weekday and weekend windows and peak speed caps.
- [ ] Show protected storage over budget, add pin and favorite controls and estimate recoverable bytes. Keep cleanup separate from imports. Require explicit confirmation before enabling scheduled deletion.
- [ ] Combine saved deletion exclusions and ignored items into one history with explicit restore actions.
- [ ] Evaluate opt-in automatic profile assignment and AI suggestions. Keep manual approval as the default.
- [ ] Offer a recoverable trash period, show its disk use and record final removal. Clean up only sidecars owned by ChannelVault.

**First acceptance test.** Subscribe to a channel with 500 videos. Select its newest 30 qualifying uploads, of which 12 are saved and 3 queued. The preview should offer 15 new downloads. Repeat the scan after queuing and get zero new entries. Older saved files stay in place until retention is reviewed separately.

## Support creators across platforms

- [ ] Show **Watch original** and **Support creator** on videos and channels. Let a creator have multiple destinations, including [YouTube memberships](https://support.google.com/youtube/answer/14915302?hl=en-GB), Patreon, stores and merchandise, paid posts, tips and other platform links. Open the official destination for payment. Keep this separate from funding ChannelVault.
- [ ] Extend channel support links to other providers. Show provenance for review, allow corrections and never guess a Patreon page from a name. Key each creator account by provider and stable account ID. Require confirmation to associate accounts across providers.
- [ ] Give each platform its own supported actions and permissions. Keep local favorites private. Only submit a like after an explicit user action on an authorized account. [YouTube API ratings](https://developers.google.com/youtube/data/reference/rest/v3/videos/rate) update personal ratings and the Likes playlist without increasing the public count. Offer the original page for public engagement.
- [ ] Never simulate views, send automatic likes or promise revenue from local playback. Support user-controlled history imports per platform. Start with a Google Takeout export because [YouTube Data API history access is restricted](https://developers.google.com/youtube/v3/revision_history).

## Watch history and playback

- [x] Preview [YouTube exports](docs/takeout.md) locally against saved and queued IDs. Preserve playlist positions, separate repeat plays and show ignored or unmatched entries.
- [ ] Suggest channels from watch history, watch lists and playlist imports. Group by provider and channel ID. Rank by distinct videos, recency and repeat visits. Exclude followed and dismissed channels, explain each suggestion, and let the user review a channel profile before subscribing. Never auto-subscribe or queue the backlog.
- [ ] Offer optional AI ranking and topic grouping for those suggestions. Start with local processing and a rules-only fallback. Make external AI opt-in and preview exactly what leaves the browser. Share only approved summaries, never raw history, credentials or export files.
- [ ] After preview, let a user explicitly confirm a per-user import. Keep a record of applied changes and make repeat imports safe. Defer Plex and other media server sync until after this workflow is tested.

- [ ] Import YouTube watch history from a user-provided export first. Match provider and video ID per user. Preview matches, duplicates and unknowns. Leave unmatched videos out of the download queue.
- [ ] Let the user choose how a history entry affects watched status. A play event alone does not prove completion. Import resume position only when supplied. Preserve newer local progress and allow an import to be undone.
- [ ] Offer manual or scheduled imports where a supported source is available. Review conflicts before syncing playback state with other servers. Imported activity must not trigger unexpected cleanup.
- [ ] Add Continue watching, saved positions, bookmarks and personal watch lists across devices.

## Queue, scheduling and operations

- [ ] Show attempt history, last error, next retry and a useful action. Retry transient failures with backoff. Hold access errors until credentials or access change. Provide bulk retry, ignore and confirmed removal.
- [x] Add [Jobs](docs/library.md#jobs) for administrators with recent worker activity, searchable steps, retry and failure details, progress and filtered downloads of logs.
- [ ] Add persistent run history for scans, imports, exports, processing, backups and scheduled tasks. Summarize distinct titles, attempts, retries, failures, bytes and unfinished work. Link results back to affected items.
- [ ] Add optional overnight summaries to the existing Apprise notifications. Offer failures only. Keep the same results visible inside ChannelVault.
- [ ] Record failed speed tests, queue errors and worker failures with a reference shared by UI and logs. Exclude tokens, cookies and sensitive URLs. Reuse a recent speed sample when a user changes their percentage.
- [ ] Keep the dashboard self-contained. Extend the 1, 7, 30, 60 and 90 day trends with per-channel growth, available space, processing savings, failure rates and time to capacity. Consider a separate opt-in Prometheus endpoint.

## Media files and storage

- [ ] Validate the [local HEVC comparison](docs/media-optimization.md) on multiple devices. Compare at similar visual quality before adding opt-in processing to profiles.
- [ ] Make repeated scans, downloads, encodes, caption imports, playback updates and metric submissions idempotent. Reuse verified results and recover interrupted work without duplicating side effects.
- [ ] Keep measurements local. Offer a previewable, optional community statistics report with an off switch. Publish only reviewed aggregates in this repository.
- [ ] Evaluate an optional Scriberr connector for missing captions. Keep original captions, local playback and transcription independent of statistics sharing.

- [ ] Record provider, source ID, channel, path, size, timestamp, codecs, streams, resolution, duration and SHA-256 before and after each transformation. Include MD5 for matching legacy records. Record the operation, encoder, settings and result. Hash the final file after embedding tags.
- [ ] Identify re-downloads by source ID, identical bytes by hash and possible alternate encodes by content comparison. Group candidates for review. Keep different edits, languages and quality variants distinct.
- [ ] Separate exact duplicate savings, stream copying, remuxing, archival compression and re-encoding in reports. Copying compatible streams preserves the encoded content. A smaller re-encode can lose quality. A zlib sample cannot predict a playable file's size.
- [ ] Offer a one-file comparison before bulk work. Stage outside watched folders, check free space on the actual destination, verify playback, streams, duration, captions and artwork, and retain the original until approval. Preserve the path and extension when the container remains compatible. Record rollback details.
- [ ] Add manual audio extraction and scheduled background exports beyond the current browser export limits. Preserve source video by default. Support audio libraries, sleep playlists and private podcast feeds.
- [ ] Give each processing task a Run now action and an independent schedule toggle, disabled initially. Set scope, timezone, resource limits and a stopping rule. Prevent concurrent changes to the same file.
- [ ] Discover CPU software encoders and test each available NVIDIA, Intel or other supported device with generated frames. Allow individual devices, per-device concurrency, CPU thread limits and explicit fallback. Leave headroom for other services.
- [ ] Document optional GPU access for Compose and Portainer. Verify each device in the deployed container. Keep CPU-only installs working. Hardware access alone must never start conversions.

## Metadata, search and media servers

- [ ] Offer independent options for embedded MP4 metadata, matching NFO files and local artwork. Preserve existing recovery tags and user-edited files. Support manual previews, missing-only backfills and scheduled updates.
- [ ] Store channel avatars, banners, posters and thumbnails separately. Choose library layouts appropriate for movies, series and audio. Test with a small library and keep canonical archive paths stable.
- [ ] Connect Audiobookshelf for audio-only channels, podcasts and extracted tracks. Allow library selection, chapter and cover metadata, and optional listening progress sync.
- [ ] Add optional Plex, Jellyfin and Emby connections with multiple named endpoints, masked API keys or tokens, connection tests, library selection and path mapping. Keep secrets out of exports, logs and browser responses.
- [ ] Support manual and scheduled refreshes, plus a single targeted refresh after verified changes. Test metadata precedence, matching and watch-state conflicts separately for each server. Keep local features usable without any connector.
- [ ] Generate timestamped captions when missing, with language selection and source labels. Index them for phrase search and seek-to-match playback. Preserve creator captions.
- [ ] Offer optional AI tags and summaries with clear attribution, review and correction. Keep manual tags when regenerating. Make any external processing explicit.
- [ ] Evaluate browser extension compatibility, optional metrics export and Unraid templates. Keep the core application independent of companion services. Evaluate Discord notifications through existing integrations before adding a bot.
- [ ] Prepare for additional providers using provider plus source ID throughout. Evaluate RSS and podcast feeds, PeerTube, Vimeo and Twitch recordings against access rules, metadata quality and maintenance cost. YouTube remains the supported video source today.

## Interface, maintenance and project support

- [ ] Finish the channel settings, downloads, search and mobile layouts. Improve keyboard navigation, contrast and empty states across themes. Keep advanced options available behind plain-language controls.
- [ ] Test the sidebar branch in Portainer before promotion. Check migrations, SQLite restore, Elasticsearch recovery, media mounts and rollback with a sample library. Keep build details and installation instructions current.
- [ ] Maintain automated tests, dependency updates and Trivy reporting. Verify findings against the published image, retain raw results and document any exceptions and their review dates.
- [ ] Add an optional Support ChannelVault link in the README and About page after choosing a recipient. Review inherited GitHub funding links. Clearly distinguish support for ChannelVault from support for Tube Archivist, retain attribution and avoid intrusive prompts.

## More ideas to evaluate

- [ ] **Library health.** Flag missing files, corrupt streams, broken sidecars and database entries without files. Start with a report and targeted repair actions.
- [ ] **Smart collections.** Save searches such as unwatched documentaries under an hour or long audio for sleep. Let collections update as the library changes.
- [ ] **Storage budgets.** Show which channels consume the most space per watched hour. Warn before a large backfill fills the cache or media volume.
- [ ] **Source availability.** Flag private or removed originals so the last local copy can be protected before cleanup.
- [ ] **Portable library manifest.** Export paths, IDs, checksums, policies and metadata references without credentials. Test rebuilding a small library from it.
- [ ] **Channel posts (low priority).** Explore a read-only Posts tab if public text, timestamps and source links can be retrieved reliably. Assess image and poll support separately. Keep posts outside upload counts and downloads.
