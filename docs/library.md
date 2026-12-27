# Finding and managing media

Overview opens by default. Choose **Settings → User → Start page on this browser** to open Library instead. This preference is local to the current user and browser. Use **Activity** in the sidebar or mobile header to see running tasks without leaving the page. Administrators can open a specific job log from there. Downloads and the matching live job show progress per stream.


Search looks for video titles, channel names, playlists and words in indexed captions. Use Videos to include tags and categories, narrow by channel or duration, or change the sort order. Spoken words opens a match at the timestamp shown. A video without indexed captions can still turn up by title.

Exact phrase uses Elasticsearch to look for adjacent terms in order. Its analyzer can normalize words and punctuation. Caption matches are limited to one indexed passage. The results show up to 30 library hits and 30 caption matches. Choose a specific tab to search that category separately. Advanced search syntax is still available, including `video:rain channel:earth` and `full:rain lang:en`.

Channels supports Cards, Large list and Compact. The browser remembers your preferred list size for your account. Compact hides banners and keeps avatars.

## Creator links

On a channel’s Videos or About page, select the avatar or name to open YouTube in a new tab. Other library links still open the local channel. Look for stores, merchandise, Patreon, YouTube memberships, Ko-fi and Buy Me a Coffee beside the name. ChannelVault recognizes direct HTTPS links in the description and public header, including a Store tab for that channel. Check the destination domain before visiting. YouTube can omit links or hide them behind a dialog.

## Subscriber counts

Use **About → Reindex channel** to refresh existing channels. Indexing makes one additional public channel request without your YouTube cookies. Opening the page reads local data. ChannelVault uses a positive extractor count first, then an explicitly labeled subscriber count from the matching public header. YouTube may round the total.

- **Reported** shows when ChannelVault last obtained the count. Only an explicit public zero confirms zero subscribers.
- **Last known** keeps the earlier count and date when a refresh supplies no usable number. Older counts may have no observation date.
- **Subscribers unknown** means there is no usable count. This includes legacy zeros without confirmation.

The optional channel-details directory under the cache mount holds the observation date, source and header links. The record must match the indexed channel ID, refresh time and count. If it is lost, reindex to collect fresh evidence.

## Removing videos

Select videos, choose Delete and review the titles and IDs. If you have selections outside the current list, clear them first. Deleting from a playlist also removes the video from the library for everyone. Cancel leaves your selection intact.

After confirmation, files are deleted one at a time. The first unconfirmed request stops the batch. Earlier deletions cannot be rolled back. Check the library before retrying.

In Application settings, turn on automatic deletion only if you want to remove watched videos permanently. The day count starts from when the video was watched. Older videos may already qualify. Turning the global setting off leaves individual channel rules in effect.

## Jobs

Administrators can open **Jobs** in the sidebar or from **Downloads**. Search for a run by name, ID, status or last issue. Select a run to see the result alongside the list. Search its steps by title, media ID or message. Copy the address to share that run with another administrator. **Pause updates** freezes this view while the worker continues.

- **Active** shows the latest step. Progress is for that step when a total is available. A download can finish before metadata processing begins.
- **Waiting** means a worker retry is pending. **Review** means the run finished with failed attempts or other issues. A later retry can still have saved the video.
- **Steps** groups repeat updates. Select a bar or expand a row for timestamps and events. Times marked with + are seconds from the start. Purple bars show the time between the first and last recorded events in a step. Single events appear as short marks. Teal bars show the requested pause before the worker continues. Amber marks issues and retries.
- Queue checks show known skip reasons and available video titles. Backups show the indexes exported, record counts and the ZIP size. Older runs may lack these details.
- **Issues & retries** narrows the log. **Event log** shows individual entries, newest first. **Save log** exports all matching retained entries in chronological order with UTC timestamps, including older matches outside the visible list. The screen uses local time. Exports can contain media titles and IDs.

History starts when the updated worker runs. The page lists up to 200 recent runs and keeps up to 2,000 events per run in Redis for seven days since the last event. Clearing Redis clears history. Direct downloads outside the worker and external Plex activity do not create jobs here.

## Download history

Administrators can use Overview → Download history to review the latest overnight window or a time range. History records queue attempts separately from the current queue. A retry can produce another entry for the same video.

## Audio and channel quality

Keep your usual video preset in Settings → Application. For a sleep or music channel, open Channels → About → Channel settings → Quality and audio, choose **Audio only (AAC)** and save. Clear any saved channel format first if present, then select **Use application settings** to inherit the global format. The global format sort still applies. Maximum quality, Up to 1080p, Compatibility and Custom are also available.

Audio only selects a separate AAC audio track and keeps the existing MP4 library path. A missing compatible track produces a queue error. Changing a setting leaves existing files alone. Re-downloading a video with this preset can replace it with audio.

To keep both, use **Download audio** on an existing video. Administrators can export the first audio track to their device without re-encoding. AAC and ALAC use M4A, and Opus uses Ogg. The export leaves the original in the library and creates no second library entry. This first version allows up to 256 MiB per export and 45 seconds of processing after probing. Those limits do not apply to queue downloads.

## Storage analysis

In Overview, select **Scan library**. An administrator can leave the page and come back to the latest scan. The worker reads MP4 files one level below the library root, compares sizes and hashes same-size candidates with SHA-256. The latest report lives in the cache. The scan never deletes, rewrites or links media.

Duplicate data counts extra copies by logical file size. Hard-linked files and symlinks are excluded from duplicate comparisons. Shared filesystem blocks can reduce actual savings. Different encodes or metadata can prevent identical footage from matching. The report shows up to 20 duplicate groups and five paths per group.

The lossless compression test samples up to 3 MiB from each of the five largest files using zlib in memory. Those sample results do not predict whole-file savings. A compressed archive would need unpacking before normal playback. No archive is created.

## Ideas for later

- Include overnight results in existing Apprise notifications.
- Generate timed transcripts when captions are missing. Keep the source, language and timestamps, and distinguish generated tags from creator tags. Keep transcoding optional.
- Offer podcast feeds and longer background audio exports.
- Use provider and source ID together when adding other services. Keep artwork roles separate for avatars, banners and TV art.
- Validate Plex library matching, browser extension compatibility and Jellyfin metadata. Evaluate [Unraid templates](https://github.com/tubearchivist/unraid-templates) separately from the application image.
