# Channel profiles and archive protection

## Channel inventory

On a channel’s Videos page, choose **Scan inventory** as an admin. The worker checks Videos, Shorts and Streams without a subscription, scan-depth cap or automatic download. You can leave the page and follow the job in Activity. **Rescan inventory** updates the snapshot. Nothing is queued, restored, deleted or subscribed by this action.

Coverage counts unique listed upload IDs with a matching library record and a nonempty MP4 at the expected path. It covers the accessible listings at scan time. Live, upcoming and explicitly restricted entries are skipped. Locally archived videos that no longer appear on YouTube stay outside this calculation. A partial scan or an empty result has no percentage.

Expand **View inventory** to filter the results. Use the eye to change a saved video's watched status. For an unqueued upload, the slashed eye opens **Download now** and **Add to queue**. Queued uploads can be promoted. Select multiple unqueued uploads to request a regular queue job. Refresh the inventory for updated totals. Ignored, excluded and unverified items have no download action here.

**Missing file** means an indexed file is absent or empty. **Not queued** means there is no library record, exclusion or queue entry. It can include uploads outside your subscription rules. **Excluded** covers intentional deletions. **Ignored**, **Queued** and **Needs attention** describe the download queue. Unverified local records are flagged separately. Titles open YouTube.

Results are timestamped snapshots under the cache mount in channel-inventory. A failed scan leaves the prior report in place. A partial scan shows its limitations. Recheck after downloads or rule changes.

## Channel shortcuts and manual cleanup

Go to **Channels → About → Channel settings → Downloads**. Select either or both shortcuts and save.

- **Shorts only** selects Shorts and clears Videos and Replays for channel scans. If the Shorts scan depth is zero, the draft sets it to 25. Adjust it in **Scan depth**. Existing queue entries, direct imports and independent playlist subscriptions keep their existing behavior.
- **Audio only** selects AAC for future transfers, including items already queued. Change the format under **Quality and audio**. If no compatible audio track exists, check Downloads. Explicitly downloading a saved item again can replace it.

Saving rules leaves existing files in place. After saving or canceling edits, expand **Clean up saved media**. This manual action permanently deletes whole files. It does not extract audio.

1. Select Videos, Shorts or Replays. Narrow the saved format to files containing video or audio-only files if needed. A specific format skips unknown stream metadata.
2. Set the minimum download age in days and the number of newest matching items to keep across the selected types and format. Zero disables that restriction. Watched only starts enabled.
3. Choose **Preview cleanup**. Check dates and titles. The estimate uses allocated file blocks, excluding sidecars. Snapshots, shared blocks and open files can reduce or delay actual recovery. Archive protection blocks this action. The preview skips pinned, favorite, in-progress, linked, missing and undated files.
4. Select up to 20 files. **Review deletion** shows only that selection and its estimated savings. Cancel or explicitly confirm within five minutes. Changes to the eligible set require another preview. Pause transfers and processing before cleanup.
5. Deletion updates the library and playlists, removes indexed comments and subtitles, and records download exclusions. If an operation stops partway, check the library and preview again. Removing an exclusion allows downloading again but cannot restore a file.

## Channel comments

As an admin, open **Channels → select a channel → About → Channel settings → Comments**. Choose a setting and select **Save channel settings**.

- **Use global setting** follows the application limit, including advanced reply limits.
- **Off** skips comment indexing for new downloads, imports and reindexing. Existing comments remain available.
- **Custom limit** requests 1 to 100,000 comments per video, even when global indexing is off. The global sort order still applies. YouTube may return fewer comments.

The channel setting survives profile changes. Saving does not start a backfill or purge. A later successful reindex can replace the old comments with a smaller set.

### Purge indexed comments

To prevent future indexing, save **Off** first. Select **Preview purge** and check the channel name, indexed comment count, comment records and video counts. A record belongs to one video and may be empty. Choose **Cancel purge** to leave the index alone or **Purge indexed comments** to confirm. A preview expires after five minutes. If records change or a batch fails, preview again to check what remains. A retry can clear leftover video counts.

The purge affects the local search index only. It leaves media files, embedded metadata, backups and YouTube unchanged. Indexing or restoring a backup can bring comments back. Explicit local imports can restore embedded comments when the channel inherits global settings. Choose **Off** to block that import path.

## Hide or delete imported playlists

In **Playlists** or a channel’s **Playlists** tab, open **Manage** on an imported playlist.

- **Hide playlist** removes the playlist from your normal lists. **Hide all playlists from** a channel also covers future discoveries. These settings apply to your account across restarts. Other accounts, direct links, subscriptions and downloads are unaffected.
- Select **Show hidden** to include matching hidden items and see your saved rules. Select **Restore** beside a rule to remove it. If both a channel and a playlist are hidden, restore both rules to see that playlist by default. Subscription and channel filters still apply.
- Admins can choose **Delete playlist** from **Manage** or playlist details. Review the name, subscription and indexed counts, then choose **Cancel** or **Delete playlist only**. This affects everyone. It removes the imported list, its subscription and its links on saved videos. It keeps media files, queued downloads, other playlists and the YouTube original. Refresh and preview again if the playlist changes or the five-minute preview expires.

A later channel scan can import the playlist again. Hide it first if you want it to stay out of your lists. Custom playlists retain their existing deletion controls.

## Playlist discovery

Open **Channel > Playlists > Scan playlists** for a one-time metadata scan, including playlists with no saved videos. Previously skipped playlists need a new scan. This can take time on large channels. Follow the job log and let the list refresh. The scan does not change the channel’s indexing setting, subscribe to playlists or queue videos.

### Playlist refresh intervals

Under **Settings > Application > Subscription Scan**, set the minimum hours between YouTube metadata checks for **Subscribed playlists** and **Other channel playlists**. For example, use 2 hours for subscriptions and 24 hours for the rest. Set either field to 0 or use **Reset** to check every time, the default. The range is 0 to 720 whole hours.

These windows apply during channel playlist discovery and after a download batch. Each scan still checks the channel for new playlist IDs. Recent playlists reuse their saved order and metadata. Newly saved videos can join a cached playlist immediately. Once a playlist is due, the next scan fetches the full list to pick up reordering and removals. If a playlist belongs to both groups, the subscription window applies.

The intervals do not start new jobs or change scheduled subscription scans for missing videos. Use **Reindex > Playlist only** to fetch a playlist immediately without refreshing all its saved videos. **Playlist page size** controls how many entries are considered for the download queue.

The channel tab starts on **All available** for that creator. The sidebar’s **Playlists** page starts on **Subscribed**. Use the subscription dropdown in either view to switch between **Subscribed**, **All available** and **Unsubscribed**. YouTube can omit private or unavailable playlists.

On the sidebar’s **Playlists** page, open **All channels** and search by name or channel ID. Check one or more channels and choose **Apply**. This searches all indexed playlist owners, including channels without subscriptions. Each playlist must match the subscription status and one of the selected channels. Press Escape to discard pending changes. Choose **All channels** to clear the channel filter. Custom playlists have no channel and appear under **All available** with **All channels** selected.

Changing a filter returns to the first page. The URL keeps the filters when you reload or return from a playlist. Filtering never changes subscriptions or starts downloads.

Start with one subscribed channel. You need an administrator account to make these changes. Existing channels keep their current settings until you assign a profile or save overrides.

## Subscribe, scan or reindex

- **Subscribe** adds a channel to future subscription scans. Select **Scan these channels now and queue missing videos** to scan the submitted channels immediately.
- For an existing subscription, open **Channels → select a channel → About**. Save any policy changes, then choose **Scan and queue missing videos**. Check **Jobs** for the result. The scan applies the saved scan depth, limits, date filters and exclusions. It leaves other channels and playlists alone and does not start the download queue. For manual-only channels, use **Download newest videos once** to pick titles.
- **Reindex** refreshes metadata for channels and existing library items. It does not queue missing uploads. **Downloads → Rescan subscriptions** runs the broader scan and can start downloads if automatic start is enabled.

**Download order** counts pending items without errors separately from those with errors. A channel can have zero ready items and still have failed downloads under **Needs attention**. See [subscriber counts](library.md#subscriber-counts) for how to check an unknown or retained value.

## Playlist dates

**Published** and **Updated on YouTube** come from the playlist metadata when available. Refresh an existing playlist to pick up those dates. **Created** records the creation date of new custom playlists. **Last refreshed** is when ChannelVault checked the playlist.

When publication is unknown, the dates of saved videos give a sense of the playlist's age. They cover only indexed videos marked as downloaded. A video can predate its playlist.

## Playlists and watch status

Click the thumbnail, channel name, title or background of a playlist card to open the playlist. Checkboxes and management controls work independently. Watched and unwatched counts cover downloaded entries only. A missing or empty media file cannot be played. If a video is indexed but its file is unavailable, check the media mount before trying to download it again.

Click a saved video title or thumbnail to start at that video in playlist order. Starting a video pauses previous ChannelVault playback in the same browser profile and origin. Open a playlist and choose **Play all** or **Shuffle**. Both use all saved entries in the indexed playlist, including other pages and entries hidden by the video filters. Playback stops after the last entry. Previous and Next follow the current play order. **Stop autoplay** leaves the current video open.

The gray slashed eye marks an unwatched saved video. The highlighted eye marks a watched video. Select the eye to change the status. Marking a video watched clears its resume position and can make it eligible for configured watched cleanup.

Administrators can expand **Missing videos** and select the slashed eye for an unsaved entry. **Add to queue** uses the regular schedule. **Download now** requests one video outside the schedule and waits for an active transfer. An already queued item can be promoted. Ignored and excluded entries stay blocked. Follow the job to check extraction, channel limits and availability. A submitted request does not guarantee a successful download.

In **User settings → Appearance → Missing playlist videos on this browser**, choose gray titles (default) or YouTube links. Admins can also use titles to add missing YouTube videos to the scheduled queue or download and play. Stay on the playlist while waiting for playback. The page checks for completed media for up to 30 minutes and waits for the tab to be visible. Leaving the page or choosing **Stop waiting** leaves the download queued. Browser autoplay rules may require pressing Play. Partial files are never streamed.

## Download all missing

Open a YouTube playlist and select **Download all missing** to check the full indexed playlist, including entries outside the visible page. Refresh the playlist first if its membership changed. The button skips saved, pending, ignored and excluded videos and checks repeated entries once. It works on subscribed and unsubscribed playlists.

Follow the job to see how many videos entered the regular queue. Unavailable videos and uploader limits can reduce that count. The action leaves subscription settings, **Up next** and download windows unchanged.

## Follow only future uploads

Open **Channels → select a channel → About**, check **Follow only future uploads** and select **Save channel settings**. The server records the start time for this channel. Previewing an unsaved switch uses the current time. Saving other settings, changing profiles and restarting preserve the original time. Saving with the switch off allows older matching uploads again. Re-enabling it starts a new period.

Channel subscription scans, **Preview uploads** and **Download newest videos once** use this boundary alongside the existing filters, limits and scan depth. ChannelVault checks publication times for recent candidates because channel tabs can show rounded dates. This can make scans slower. It skips new candidates without a usable date or a confirmed timestamp later than the start. A direct video import or independent playlist subscription can still add an older video.

This option does not subscribe the channel or change its schedule. Existing files, pending downloads, ignored items and deletion exclusions stay in place.

## Review a profile suggestion

After adding a subscription, click **Review profile suggestions**. This reads the channels already recorded in the subscription job. If the job is still running, check again when it finishes. You can also open **About → Channel settings** on an indexed channel.

ChannelVault matches channel tags and the tags and categories of up to 20 recently downloaded videos. If none match, it checks the historical YouNiverse catalog. A single matching group uses the default profile assigned in Media processing. Mixed groups or a missing assignment require a manual choice.

**Try Gaming in draft** is an example of the suggested action. It keeps channel overrides. Changing the profile dropdown manually resets those overrides on save. Review the draft and choose **Save channel settings** or **Cancel**. The suggestion itself never assigns a profile. An immediate scan requested during subscription uses the settings in effect when it runs.

## Try a profile

1. In **Settings → Application → Channel profiles**, choose a reusable profile. Edit it, duplicate it or create your own. Reset restores a built-in to its factory rules and a custom profile to the version you first saved. Remove a custom profile only after detaching it from every channel.
2. Open **Channels → select a channel → About**. Choose **Gaming** for the last 30 days of uploads, up to 1080p and a retention review after 90 days from download. Change just the fields that should differ for that channel.
3. Use **Scan depth** to choose how many recent videos, Shorts and replays to check. Blank inherits the application setting and zero skips that tab. Under **Filters**, try two indexed playlists such as "Fallout 3, Elden Ring", include "guide, walkthrough", exclude "trailer" and set 10 to 30 minutes. **Preview uploads** checks the draft against YouTube without adding anything to the queue. **Review saved videos** uses your local index. Neither action changes existing files.
4. Choose **Save channel settings**. Verify it after reloading. The next subscription scan uses the new rules. Changing a policy leaves pending items in place. Enabling **Index channel playlists** starts a playlist scan on save. The editor saves profile rules first, then writes only changed channel options and reads them back. If verification fails, reload and check both groups before retrying.
5. On **About**, turn on **Always archive this channel** to protect it from automatic cleanup. This saves immediately. For up to 100 channels, use **Settings → Application → Channel profiles → Archive protection for multiple channels**. Confirm the selected names before applying or removing protection.

## Check a date cutoff

1. On the channel's **About** page, set **Published on or after** to a date with known uploads on both sides. Set **Published within (days)** to 0 to disable the rolling window. If both filters are active, the upload must pass both. The fixed cutoff includes the selected day in the server timezone.
2. Set **Newest uploads** to 10 and click **Preview uploads**. Check that older titles show **Before publication cutoff** and undated titles show **Unknown upload date**. YouTube can supply approximate dates, so check titles near the boundary. The preview leaves the queue unchanged.
3. Save, reload and preview again. Check the next subscription scan against the preview. The newest limit applies within each scan. Without a saved-video limit, a channel can accumulate more than 10 saved videos as new uploads arrive.

## Limit a channel or download a set once

Open **Channels → select a channel → About → Channel settings**. These are separate controls.

| Control | What it does |
| --- | --- |
| **Saved-video limit** | Caps new downloads across all video types for that uploader. Pending items, including failed attempts, reserve space. Set 0 for unlimited. |
| **Newest uploads** | Restricts each subscription scan to the newest matching titles. Set 0 to use the available scan depth. The smaller active limit applies when both are set. |
| **Download newest videos once** | Previews up to 500 titles using saved filters and limits. Select the exact titles to queue without changing subscriptions or the schedule. |

For a gaming channel, set **Saved-video limit** to 10 and save. Eight saved and one pending leave one space. At ten saved, the worker pauses further downloads for that channel and continues with other channels. Lowering a limit leaves the existing library and queue intact. Review existing pending titles before enabling a cap. They keep their place in the queue. A transfer already underway can finish.

For a one-time copy, save or cancel any edits, open **Download newest videos once**, enter 10 and choose **Preview newest**. Check the titles, deselect any unwanted matches and choose **Queue selected**. Confirm within 15 minutes. The job rechecks the uploader, available space and exclusions. Follow it in **Jobs** to see how many were added. For ongoing subscriptions, preview selections apply only to that one request. Use saved filters to restrict future scans.

The count is a window over eligible uploads visible in the configured scan depth. Saved, queued, ignored and excluded matches keep their places. If the second of ten matches was deleted, the preview skips it without substituting number eleven. A later scan sees the current source list, which can change when the uploader removes a title. Set **Published on or after** to keep older uploads out of channel scans permanently.

## Prevent repeat downloads

**Delete Video** selects **Do not download again** by default. Clear it to permit future downloads. Bulk library deletion, channel deletion and playlist deletion with videos also exclude the removed videos. Removing only playlist metadata, clearing a pending item, automatic cleanup and finding a missing file do not create exclusions. Deletions from before this upgrade cannot be inferred.

To allow a title again, open **Do not download again** on the channel's About page or **Settings → Application → Channel profiles** for all channels, including removed channels. Select **Allow again**. This removes the exclusion. Future scans or retries can pick up the video. It does not recover the deleted file, start a download or clear a separate ignored status.

### Deployment checks

- [ ] On a test channel, preview with a smaller scan depth and a title filter. Cancel and reload. Save a second draft, reload, and check the effective quality and SponsorBlock setting. Leave automatic watched cleanup unchanged.
- [ ] Protect two channels in Settings. Check their About pages and verify that the profile, per-channel overrides and future-only dates are unchanged.

- [ ] Use an existing test channel with more than ten eligible titles. Save a cap of 10, reload and compare the saved and pending counts.
- [ ] Preview the newest ten on a channel with free space. Deselect a title and confirm that only the checked IDs are submitted. Verify that the subscription and schedule stay unchanged.
- [ ] At capacity, confirm that a rescan and **Download now** cannot add another video. Verify that a second channel still downloads.
- [ ] Delete one disposable video with the default checked. Scan the same channel and a playlist containing the deleted ID. Confirm the ID stays excluded and the channel scan does not substitute an older title.
- [ ] Restart the app, check the exclusion list, then use **Allow again** and preview. Confirm that no immediate transfer starts. Repeat after an index rebuild on an isolated copy.

## Check local totals

Open **Channels** in Compact, Large list or Cards. Compare the saved count, size and last download with a known channel. Size is omitted if any indexed video lacks a size. Admins also see queued and ignored counts. These numbers come from the local indexes. Opening the list does not contact YouTube, check files on disk or change the queue.

## Which settings win?

A channel's explicit policy changes take precedence over the linked profile. **Quality and audio** shows which format will apply. A blank format uses the saved channel format, then the application setting. To inherit the application setting directly, clear any saved channel format, select **Use application settings** and save. Global format sorting still applies.

SponsorBlock defaults to **Use application settings**. Explicit **On** and **Off** stay with the channel across profile changes. The same applies to scan depth, playlist indexing and automatic watched cleanup. **Reset profile overrides** affects only the rules from the profile editor. **Cancel** discards all unsaved changes.

Editing or resetting a profile updates all linked channels except their explicit overrides. Switching profiles in the individual editor resets the draft overrides. Applying one saved profile to several channels in Settings preserves their individual overrides and archive protection. Start with a few channels. Each batch can contain up to 100.

## What gets downloaded?

- These discovery rules apply to channel subscription scans. Direct imports and separate playlist subscriptions use their own discovery rules. Saved-video limits and deletion exclusions still apply. An assigned format and active window can still affect downloads for that channel.
- Your existing scan depth controls how far ChannelVault looks on each available tab. Zero disables that tab. Increasing the age range does not increase the scan depth. YouTube can return approximate dates. Items without a usable date are skipped when an age limit is active.
- Filters narrow the list before the newest limit is applied. Eligible saved, queued, excluded and ignored items within the scanned results count toward that limit. Use comma-separated title phrases or exact indexed playlist names or IDs. A playlist filter requires the playlist to be indexed first.
- Live and upcoming items wait. Members-only items identified by the source require opt-in and an account with access. The source may only report restrictions when a download starts.
- Manual imports only skips automatic channel discovery. It leaves existing queue entries alone. With a custom daily window, both the global and channel windows must permit a new transfer. Times use the server timezone. Check for overlap again after changing the global window. A transfer in progress can finish.

## Retention and deletion

The general retention default starts at **Keep everything**. Choose inheritance to follow it. An explicit profile or channel rule can instead flag videos by days since download, days since watching, newest count or decimal GB. Protected videos still consume space.

**New retention rules are review only.** Existing automatic watched-video deletion stays active wherever you already enabled it. Turning on **Always archive this channel** protects the channel from that automatic cleanup and retention review. The Archive profile alone does not disable existing watched cleanup. Manual deletion is still possible. Removing protection can make files eligible at the next cleanup.

## Deployment notes

Back up SQLite and the Elasticsearch index before deployment. Start all app and worker processes from the same build. Django stores profiles and exclusions in SQLite. Keep the persistent cache and SQLite backup alongside Elasticsearch backups. Elasticsearch snapshots alone do not contain these settings. Existing Elasticsearch channel settings are left in place. Verify the migration with `python manage.py showmigrations channel` in the app container. Check that both 0001_initial and 0002_videoexclusion are marked applied.

Before rolling back, remove custom channel windows while running the new build so their scheduled tasks are removed. Check existing automatic deletion settings first. Older builds do not enforce the new protection switch.


## Playlist actions

Use **Play all** or **Shuffle** for all saved entries, including later pages. Reverse order changes the shared playlist order. The watched button marks all saved entries watched unless every saved entry is already watched, in which case it clears their watched status. **Reindex** offers the playlist, saved videos or both. **Download missing** appears for eligible gaps only. Expand **Missing videos** to request a single item or add a selection to the regular queue.

**Select page** applies to the displayed page. **Play selected** plays checked saved videos in playlist order across pages. **Select all saved** includes other pages and filtered-out saved videos in the playlist. Review file deletions carefully. Deleting imported playlists from Playlists keeps media, while deleting saved videos removes files and creates download exclusions. Multi-item requests can partially succeed. Check the refreshed list before retrying.
