# Settings → Application

These are server-wide controls for administrators. Expand a section to see its options. For text and number fields, use **Update** to commit a change. **Reset** returns the field to its default. Read any confirmation before changing retention or restoring a snapshot.

## Updates and monitoring

- **Update channel** selects which builds to compare. Automatic follows the running image. Main follows `:latest` and Develop follows `:nightly`. Off stops checks. **Check now** queries GitHub. A ready result means build and recovery checks passed. You still choose when to [change the image](../image-sources.md).
- **Performance monitoring** starts off. Enable **API requests** for server timings and errors, **Browser performance** for page loads and script errors, or **Player performance** for startup, buffering, potential overlaps and anonymous playback counts.
- **Keep metrics for** sets retention from the current UTC hour through 30 days. Shortening it can remove older data immediately. Switching off collection leaves existing counts until they expire. Refresh to read new totals.
- **Anonymize for sharing** exports totals only. Otherwise the report includes build and export time. Review the JSON before sharing. Clearing counters is irreversible. [What each metric measures](../monitoring.md)

## Subscription Scan

| Option | Effect |
| --- | --- |
| Videos, Live Streams and Shorts page sizes | Set how many recent items to check per type. Start with 50 or fewer. Use zero to skip streams or Shorts. |
| Playlist page size | Limit the number of items checked in a playlist scan. This is separate from the number of results shown in Library. |
| Subscribed playlists (hours) | Minimum interval for repeat checks on followed lists during channel discovery and after downloads. |
| Other channel playlists (hours) | Separate interval for other known lists. New lists and saved videos can still be matched. |
| Autostart download subscriptions | Give new subscription items automatic download priority. Check the [download window](scheduling.md) before enabling this on a large library. |
| Fast add | Use bulk listing data to populate the queue quickly. Initial metadata can be less complete. Provider cooldowns still apply. |

For example, enter 2 hours for subscribed lists and 24 for other channel lists. These are minimum gaps between eligible checks. They do not create schedules. Use whole hours from 0 to 720. Zero or Reset checks each time. Direct subscription scans and individual playlist reindexing still check the source.

## Channel downloads and profiles

Set general defaults here. Use **Manage profiles** for reusable rules and a channel’s **About** tab for individual overrides. Review the affected channels before applying a profile. Existing overrides can take precedence.

- **Schedule** can follow the application window, allow manual imports only or use a daily channel window.
- **Scan depth**, content types and **Published within (days)** narrow what is discovered. **Minimum minutes** and **Maximum minutes** narrow by duration.
- **Saved-video limit** limits the saved collection. **Newest uploads** limits a selection. Check [retention and deletion](../channel-policies.md#retention-and-deletion) before enabling cleanup.
- Use [channel policies](../channel-policies.md) for inheritance, comments, one-time requests, filters, exclusions and the effect of each rule on existing files.

## Downloads

| Option | Choose it when |
| --- | --- |
| Maximum quality | Prefer the best available video and audio with a combined-format fallback. Allow extra space. |
| Up to 1080p | Cap resolution for a smaller archive. |
| Compatibility | Favor formats that play on a wider range of devices. |
| Audio only (AAC) | Save audio for a podcast or listening library. |
| Use yt-dlp defaults | Let the downloader select the format. |
| Custom | Enter the format expression in `-f` and the sort preference in `-S`. Blank uses the default. Saving a preset clears a custom sort. |

Choose **Save quality and speed** after editing. A channel override takes priority over the application default.

**Download limit** accepts Mbps or KiB/s. Leave blank for unlimited. To use a percentage, test server speed first. The test downloads two 25 MB samples from Cloudflare. The resulting limit uses that measurement. Actual provider speed may differ.

**Retry threshold** in KiB/s tells yt-dlp when sustained low speed should trigger a retry. Blank disables it. **Wait between downloads** adds seconds between transfers and manual imports. Metadata scans handle provider backoff separately.

**Automatically delete watched videos** can remove shared media after the configured number of days. Leave it off until you understand the shared watched flag and have reviewed channel overrides. Turning off the global rule does not clear separate channel rules.

## Metadata, subtitles and comments

- **Metadata language** requests translated titles and descriptions where available. It does not select an audio track. **Embed metadata** writes information into media files. See [Actions](actions.md) for existing files.
- **Choose subtitle language** accepts comma-separated language codes such as `en,es`. Selecting a language reveals more controls. **Enable auto generated subtitles** allows less accurate machine captions as a fallback. **Enable subtitle index** makes downloaded text searchable and adds database work.
- **Index comments** controls how many comments to fetch. Leave it unset if you do not need them. For example, `1000,all,all,50,2` limits the total to 1,000, allows any number of parent threads and replies within that total, caps each thread at 50 replies and limits depth to two levels. The five fields are total, parents, replies, replies per thread and depth. Large choices slow indexing.
- **Comment sort method** selects top or new when fetching comments. The choice appears after you enable comment indexing. [Per-channel comments](../channel-policies.md#channel-comments)

## YouTube access

**YouTube cookies** let the server use your signed-in session. Import only a Netscape-format cookie file from your own account. Save, then validate. Revoke access if you no longer need it. **Managed by deployment** means the operator controls the value outside the page. Never share the contents in a report.

**PO token provider URL** is the base address of a trusted BGUtil service. Leave it blank unless you run one. It does not grant access to members-only content. [Protect credentials and keys](../credentials.md)

## Integrations

- **API token** authenticates automated requests. Show it only when copying to a trusted client. Hide it afterward. Revoke invalidates the token, so update any clients that depend on it.
- **Return YouTube Dislike** retrieves crowdsourced dislike information. **SponsorBlock** retrieves community timestamps for skipping segments. Review channel overrides and enable external lookups only when you want them.
- **Enable Cast** exposes casting on supported clients. Test the receiver’s access to the server before relying on it. Keep the archive private.
- [Plex sync](../plex.md) is an optional integration with its own setup, preview and scheduling requirements.

## Snapshots and experimental features

**Schedule daily index snapshots** creates deduplicated Elasticsearch recovery points. **Create snapshot now** requests one immediately. Use **Load More** to find an older date. **Restore** replaces the active catalog. Stop other jobs, check the date and preserve a separate recovery copy first. Later changes may disappear. Snapshots do not back up video files, credentials or account data.

**Experimental features** enables the [Takeout preview](../takeout.md) under Actions or [compression trials](processing.md) under Processing. Enabling trials can resume pending work. Review the planner first.

[All help pages](README.md)
