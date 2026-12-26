# ChannelVault roadmap

Start with a question most people have when they subscribe to a channel. **Which uploads do I want, and how much of the channel do I want to keep?**

Checked items describe the indicated branch or candidate. Test the channel policies on a sample library before promoting the branch. The remaining ideas have no release dates.

## Playback and library architecture

### Phase 1. Player and metadata candidate

- [x] Adapt the [Tube Archivist player](https://github.com/tubearchivist/tubearchivist/commit/40549d39) and [chapter support](https://github.com/tubearchivist/tubearchivist/commit/a912e589). Load enhanced controls on demand. Allow browser controls under Settings > User. Keep the chapter menu available in either mode when actual cues exist.
- [x] Keep fractional times when indexing, restoring embedded metadata and returning video details. Preserve existing chapters during partial refreshes. Older items without cues still play. No automatic library backfill.
- [x] Handle missing channel tabs in subscription scans and policy previews. Respect an explicit empty list and disabled content types. Update downloader and notification dependencies.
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

- [ ] **Import channel playlists.** The current channel indexer skips playlists with no downloaded entries. Let users browse accessible playlists, preview counts and choose metadata only, queue missing entries or follow new additions. Default to metadata only. Allow a one-time import without subscribing.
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

## Sidebar candidate · Channel policies

See [Channel profiles and archive protection](docs/channel-policies.md) for setup and rollback.

- [x] Create, edit, duplicate and reset reusable profiles. Assign them individually or in batches. Preserve original settings and allow channel overrides.
- [x] Filter channel subscription scans by age, newest count, video type, duration, title, indexed playlists, local watched status and known membership restrictions. Preview uploads and select quality or audio formats.
- [x] Offer manual imports, global scheduling and narrower channel windows. Gaming starts with the last 30 days of uploads, a 90-day retention review and up to 1080p.
- [x] Start general retention at Keep everything. Review by age, watched date, count or size. Protect channels from automatic watched cleanup independently from Library.

### Next checks and improvements

- [ ] Run the acceptance test below with a real library. Verify existing overrides, overnight results, archive protection and daylight saving transitions.
- [ ] Show effective defaults and scan coverage, support a fixed start date and explicit backfill, and track the last successful scan. Handle premieres, featured uploads and upcoming events.
- [ ] Show matched rules, estimated bytes and access problems. Distinguish missing sign-in, expired sessions, missing entitlement, private, unavailable and temporary failures.
- [ ] Offer explicit ignore for watched items separately from skipping. Offer both video and audio together, with fallback controls.
- [ ] Preview bulk changes, next opening times and schedule conflicts. Add weekday and weekend windows and peak speed caps.
- [ ] Show protected storage over budget, add pin and favorite controls and estimate recoverable bytes. Keep cleanup separate from imports. Require explicit confirmation before enabling scheduled deletion.
- [ ] Keep a deletion and ignore history keyed by provider and source ID. Prevent automatic re-downloads, with an explicit restore or re-download action.
- [ ] Offer a recoverable trash period, show its disk use and record final removal. Clean up only sidecars owned by ChannelVault.

**First acceptance test.** Subscribe to a channel with 500 videos. Select its newest 30 qualifying uploads, of which 12 are saved and 3 queued. The preview should offer 15 new downloads. Repeat the scan after queuing and get zero new entries. Older saved files stay in place until retention is reviewed separately.

## Support creators across platforms

- [ ] Show **Watch original** and **Support creator** on videos and channels. Let a creator have multiple destinations, including [YouTube memberships](https://support.google.com/youtube/answer/14915302?hl=en-GB), Patreon, paid posts, tips and other platform links. Open the official destination for payment. Keep this separate from funding ChannelVault.
- [ ] Discover creator-published HTTPS links in source metadata. Show the destination and provenance for review, allow corrections and never guess a Patreon page from a name. Key each creator account by provider and stable account ID. Require confirmation to associate accounts across providers.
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
