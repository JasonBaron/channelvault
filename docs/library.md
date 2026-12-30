# Finding and managing media

Overview opens by default. Choose **Settings → User → Start page on this browser** to open Library instead. This preference is local to the current user and browser. Use **Activity** in the sidebar or mobile header to see running tasks without leaving the page. Administrators can open a specific job log from there. Downloads and the matching live job show progress per stream.

Administrators can choose **Download videos** on Overview and paste one video URL or ID per line. **Download now** requests only those videos, even outside the overnight window. Active transfers finish first. Live links require an available replay. **Download channel** queues a one-time scan unless you also select **Also subscribe to future uploads**.

Under **Settings → User → Appearance → Theme**, try Fjord (dark teal), Ember (dark plum and orange) or Linen (warm white and green). Built-in themes follow your account. Choose **Download template** to save a JSON palette, edit its colors, then choose **Import theme** and review the sample before applying it. Applying a palette replaces the previous import for this account on this browser. Select any built-in theme to remove it. The existing Custom stylesheet stays available.

The version 1 template accepts a name up to 32 characters, a light or dark scheme and six colors in `#RRGGBB` format. Keep the file under 4 KiB. Text, accent and secondary colors must contrast with both backgrounds by at least 4.5 to 1. Buttons use white text. The browser reads the file locally. CSS and external assets are unsupported.

In **Settings → User → Appearance**, expand **Sidebar order on this browser**. Move links within Browse or Manage. The order applies to the desktop sidebar and mobile menu for your account on this browser. Reset order restores Overview, Channels, Playlists, Library and Search without changing your start page.

In **Library → All channels**, search by name or channel ID, check one or more channels and apply. The picker includes channels with saved videos even when they have no playlists. The same filter applies to Continue watching and Cinema. Changing the selection starts on the first page. Bookmark the filtered URL or choose All channels to clear it. Sort by **Published** descending for new releases or **Downloaded** descending for recent additions.

Search looks for video titles, channel names, playlists and words in indexed captions. Use Videos to include tags and categories, narrow by channel or duration, or change the sort order. Spoken words opens a match at the timestamp shown. A video without indexed captions can still turn up by title.

Exact phrase uses Elasticsearch to look for adjacent terms in order. Its analyzer can normalize words and punctuation. Caption matches are limited to one indexed passage. The results show up to 30 library hits and 30 caption matches. Choose a specific tab to search that category separately. Advanced search syntax is still available, including `video:rain channel:earth` and `full:rain lang:en`.

Channels supports Cards, Large list and Compact. The browser remembers your preferred list size for your account. Compact hides banners and keeps avatars.

## Keep watching while you browse

Start a video and open another ChannelVault page in the same tab. A small player stays in the lower right. Select its title to return to the video or use the X to stop playback. Choosing another video replaces the current one. An active playlist can advance in the small player while you stay on the page you opened.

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

## Resume a playlist

**Play all** starts at the beginning of the saved entries, including those on later pages. **Resume** shows your place and restores the track, time and playback mode for your account on this server. Each playlist has its own bookmark. Playing a video outside the playlist leaves that bookmark alone.

Position saves about every ten seconds during playback, on pause, after a seek and when leaving the page. Finishing the final item clears the bookmark. Resume follows the current playlist order by video ID. If that video is missing, it tries the next saved ID from the previous run. Shuffle and selected runs preserve their order and skip entries that are no longer available.

**Listen all** plays saved entries in audio only. It uses the same admin permissions and limits as [Listen](#audio-and-channel-quality) and prepares one track at a time. Audio-only library files play directly. Use Next to skip a failed track, retry it or switch to video. Playback stays in the chosen mode across tracks.

## Video actions

In **Settings → User → Video actions on this browser**, choose Buttons, Icons or Icons and text (default). The video page shows the publication date, file size and public counts below the title. **Show more** reveals tags, stream information and the last refresh date.

Admins can use **Refresh** for one saved video. **Details only** merges available titles, descriptions, tags, likes and views. **Comments only** respects channel settings and retains existing comments if the source returns none. **Refresh all** runs the existing full reindex, including artwork, chapters and enabled comments. Follow progress in Jobs.

Like and Dislike save one personal rating per account and video in the application database. Press the selected thumb again to clear it. Ratings survive reindexing and removing a media file. The normal startup migration creates the ratings table.

### Optional YouTube ratings

Local votes stay in ChannelVault. Only separate YouTube actions need a Google OAuth client. Use the same Cloud project for each step.

1. Select or create a project in [Google Cloud](https://console.cloud.google.com/apis/library/youtube.googleapis.com) and [enable YouTube Data API v3](https://developers.google.com/youtube/data/getting-started).
2. Open [Google Auth Platform](https://console.cloud.google.com/auth/branding). Set the app name, support address and developer contact. For a personal account choose External. While the app is in Testing, add the Google account you use for YouTube under **Audience → Test users**. See [Google’s consent setup](https://developers.google.com/workspace/guides/configure-oauth-consent).
3. Under **Data Access**, add `https://www.googleapis.com/auth/youtube.force-ssl`. This [YouTube permission](https://developers.google.com/youtube/v3/docs/videos/rate) grants more access than ratings alone. Review the consent prompt before proceeding.
4. Open [Clients](https://console.cloud.google.com/auth/clients) and choose **Create client → Web application**. Under **Authorized JavaScript origins**, copy the origin shown in **Settings → User → YouTube ratings → How to get a Google OAuth client ID**. Include the browser scheme, hostname and any nondefault port. Omit the page path and trailing slash. Use HTTPS outside localhost. This [popup flow](https://developers.google.com/identity/oauth2/web/guides/get-google-api-clientid) needs no redirect URI.
5. Select **Create** and copy the public client ID ending in `.apps.googleusercontent.com`. Keep the client secret out of ChannelVault. No Portainer changes are needed.

Enter only the public client ID in **Settings → User → YouTube ratings**. Clear it to disable sharing in that browser. Choose a thumb, then the matching YouTube action and **Continue with Google**. To remove a rating on YouTube, clear the local vote and choose **Remove YouTube rating**. The browser requests permission for that action and sends the rating directly to Google. ChannelVault does not store the access token. YouTube updates your personal rating and Likes playlist without changing public counts.

## Audio and channel quality

On a saved video, administrators can select **Listen** beside the chapter picker. The original player continues while the server prepares a temporary copy of the first audio track. The browser receives the whole track before switching. **Back to video** returns to the original picture. Switching preserves position, speed and pause state. The option applies to the current item in this browser and uses the audio export limits below. Your browser must support the audio format. Audio-only library files already use the compact player.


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

## Watch history

In Library, hover over a Continue watching suggestion or move keyboard focus to it. Choose the X to hide it. Touch screens show the button directly. This keeps the position, playlist bookmark and watched status. A new partial play can return the video to Continue watching.

Open **Watch history** in any Library layout. Use **In progress only** to find unfinished videos, including dismissed ones. **Resume** uses the saved time. **Start over** and **Replay** start at zero. Unavailable items cannot start playback.

History shows the latest known activity for each video on your account, including imported Plex observations and older saved progress. Older completed plays without a personal record cannot be reconstructed from the shared watched flag. The player uses the originating playlist when known and skips unavailable items. Older progress needs a single matching bookmark. If the playlist no longer contains the video, the video opens on its own.
