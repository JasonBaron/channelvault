# Download order and subscription checks

Under **Downloads > Download order**, enable **Rotate channels** and choose a default publication order. Search for a channel to give it a different order or priority. Select **Save order**. The worker uses the changes the next time it picks a video. Existing downloads continue. No subscription scan is needed.

- High goes before Normal, then Low. A large High backlog can keep lower tiers waiting.
- Channels in a tier take turns. A channel that has never had a turn goes first, starting with the oldest queue entry. Redis remembers turns between runs. An attempted download uses a turn even if it fails.
- Newest and oldest use the original publication date. Undated items come last. The Downloads list is a browsing view and can differ from the order the worker uses.
- **Download now** runs selected pending videos in request order by default, even outside the schedule. The current video finishes first, then **Up next** runs before regular queue selection resumes. Repeated clicks keep the same position. Open the link in Downloads to follow the shared job. The worker rechecks pending status, exclusions and channel capacity before transfer. YouTube verification still pauses downloads.
- **Up next** shows waiting **Download now** requests below the active transfer, across all pages and filters. Expand a row for links and queue actions. These videos still count toward the pending total and appear only once on the page.
- Select multiple waiting videos to move them together to the top or bottom, or remove them from Up next. Expand a waiting video to **Move up**, **Move down**, **Move to top** or **Move to bottom**. **Remove from Up next** leaves the video pending with its regular priority and schedule. Select **Download now** again to add it at the end. The active transfer stays in place.
- Outside the download window, only the requested videos run. **Stop** cancels the immediate run and leaves unsaved videos in the normal queue.
- **Prioritize** moves an item ahead of the regular rotation and respects download windows. Automatic-only runs remain limited to auto-start items. Full scheduled runs rotate all eligible pending items, including older backlog. Ignored items and unresolved errors stay out.
- With rotation off, individual requests come first, then subscribed playlist videos, then the remaining queue. Within each of the last two groups, auto-start videos go first, then queue arrival order. Saved channel preferences remain available.

## Move scheduled downloads

Use the four arrow buttons on a pending video to move it to the top, up, down or to the bottom. For a group, check the videos or select the page, choose a move and select **Apply**. Moves accept up to 500 videos. Deselect rows with errors before moving the group. **Move to top** puts selections first, in displayed order. **Move to bottom** puts them last. The worker runs eligible First items, then the automatic queue, then eligible Last items. The automatic queue still follows priority, playlist membership and channel rotation. Last items can wait if new automatic work keeps arriving.

**Move up** from automatic joins the end of First. **Move down** joins the start of Last. Within First or Last, each click shifts each selected run one position while preserving its order. **Auto** restores automatic order. Moving back past the inner edge or choosing **Restore automatic order** returns the video to rotation. Positions apply across pages and filters and persist in the cache database until an attempt starts or the entry is removed. A move never starts a download, interrupts a transfer or bypasses a schedule. **Download now** remains separate. In **Up next**, the same arrows and bulk moves follow the visible waiting order. Remove from Up next returns videos to the regular queue. The current transfer keeps running.

## Subscription checks

Under **Settings > Scheduling > Check subscriptions for new uploads**, choose a weekday and server time, twice weekly, daily, manual only, or a custom schedule. Save to change when subscriptions are checked. **Manual only** removes the automatic subscription check. You can still use **Rescan subscriptions** on Downloads. The existing queue, download window, and metadata refresh schedule are independent.

On **Downloads**, admins can choose **Pause scan** during a full subscription check. ChannelVault finishes the current metadata request and saves the items it found. Choose **Resume scan** to continue. After a restart, an active scan resumes automatically and a paused scan stays paused. A partially scanned source may be read again. Videos already queued or archived are skipped.

The download window controls automatic video transfers. A scan can still collect metadata and queue videos while the window is closed. **Download now** remains a separate manual action.

### Scan speed and provider limits

**Settings > Application > Subscription Scan > Fast add** uses listing metadata in bulk. New installations enable it by default. Existing choices are preserved. Turn it off if you need more detail before downloading. Some playlists still need a lookup to identify the uploader.

The transfer delay no longer adds a pause after each subscription source. Scans leave one second between metadata extractions. Inside an extraction, yt-dlp spaces webpage requests by 0.75 seconds after the first page.

On temporary provider errors, the scanner retries up to three times with increasing waits and a small random delay. A provider's requested wait takes precedence if longer. A wait over five minutes or a fourth consecutive failure stops the job with an error. A provider cooldown stored in Redis carries over to a new subscription scan while it lasts. Previously queued videos stay queued.

Under **Jobs**, Videos, Shorts and Streams can appear separately for the same channel. During a long source check the video counter shows your position within that source. The outer progress bar counts sources, including channel tabs.

A less frequent scan still checks the configured number of recent videos, shorts and streams. A busy channel can publish more than that between checks. Increase the scan depth before a manual rescan to catch missed uploads.

### Removed channels

If YouTube explicitly reports a channel removal or termination during a subscription scan, ChannelVault suspends future upload checks for that channel and records the reason in Jobs. Your subscription, saved videos, playlists, watch history and existing queue entries stay in place. Timeouts, rate limits, private videos and missing tabs do not trigger suspension.

If a channel returns, an admin can choose **Channels > Resume scans**. The next subscription scan will check it again. Independently subscribed playlists keep their own schedules.

## Subscribed playlist priority

**High · Subscribed playlist** on Downloads means the video belongs to at least one subscribed playlist. The worker checks indexed membership when picking each video. This includes pending videos added before you subscribed and new entries once indexed. You do not need to requeue anything.

With rotation on, these videos share turns with High channels. A Normal or Low channel uses those turns only for matching videos, in its configured publication order. Other uploads keep their usual priority. **Download now**, **Up next** and individual **Prioritize** requests still come first.

Overlapping subscriptions give a video one High position. When the last match disappears, its usual priority applies on the next selection. If the playlist index is unavailable, the worker logs a warning and uses normal ordering for that selection.

Priority alone never adds videos, starts a run, or bypasses download windows, channel limits, ignored items or deletion exclusions. **Download all missing** is a separate one-time action.

## YouTube verification during a download window

If YouTube asks for sign-in verification, ChannelVault leaves the video queued and pauses new download starts. Downloads shows the retry time. A queue that pauses at 5:14 AM can resume once at about 5:44 AM, following the current channel order. A different channel may get the next turn.

If less than 30 minutes remain, the retry would land exactly at closing, or YouTube challenges the queue again, downloads wait for the next window. A stopped task or a changed window cancels its scheduled retry. If verification keeps happening, check your YouTube sign-in.

This applies to the download queue during a daily window. It does not reschedule subscription checks, retry private videos, or change sign-in settings. The pause is stored in Redis and expires at the end of the window.

## Restarting during a download

Keep the existing `/cache` mount. ChannelVault saves progress in `/cache/db.sqlite3`. Recovery applies to jobs started on this version. Older builds only saved enough information for manual downloads. Restart older channel scans manually.

- **Download now** resumes explicit selections in saved order, even outside the daily window. A manual run alone never opens the regular queue.
- **Background downloads** return to the original queue with the same automatic download and channel filters. Explicit requests still go first. The interrupted item gets priority if it remains eligible. A closed window leaves the background items pending for the next scheduled run. Matching partial streams can continue when the provider supports it. Otherwise the transfer starts over.
- **Playlist discovery** saves a channel’s ordered list of playlist IDs and advances after each playlist. Repeated requests join the same job. The next worker starts at the first unfinished playlist. If interrupted during a write, the current playlist may be refreshed again. Updates use the same playlist ID and avoid duplicate video membership.

Jobs marks interrupted runs and shows replacement work separately. Explicit stops and cancellations do not request recovery. Keep a single application worker service per installation.

To test, use a disposable installation. Queue two videos, start playlist discovery and restart the app twice while the second video is downloading. Verify that the first video appears once, the interrupted transfer is retried and the scan continues without repeating completed playlists. Repeat with a closed window and a manual request. Only the requested video should run.
