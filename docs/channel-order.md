# Download order and subscription checks

Under **Downloads > Download order**, enable **Rotate channels** and choose a default publication order. Search for a channel to give it a different order or priority. Select **Save order**. The worker uses the changes the next time it picks a video. Existing downloads continue. No subscription scan is needed.

- High goes before Normal, then Low. A large High backlog can keep lower tiers waiting.
- Channels in a tier take turns. A channel that has never had a turn goes first, starting with the oldest queue entry. Redis remembers turns between runs. An attempted download uses a turn even if it fails.
- Newest and oldest use the original publication date. Undated items come last. The Downloads list is a browsing view and can differ from the order the worker uses.
- **Download now** runs selected pending videos in request order by default, even outside the schedule. The current video finishes first, then **Up next** runs before regular queue selection resumes. Repeated clicks keep the same position. Open the link in Downloads to follow the shared job. The worker rechecks pending status, exclusions and channel capacity before transfer. YouTube verification still pauses downloads.
- **Up next** shows waiting **Download now** requests below the active transfer, across all pages and filters. Expand a row for links and queue actions. These videos still count toward the pending total and appear only once on the page.
- Expand a waiting video to **Move up**, **Move down** or **Move to top**. **Remove from Up next** leaves the video pending with its regular priority and schedule. Select **Download now** again to add it at the end. The active transfer stays in place.
- Outside the download window, only the requested videos run. **Stop** cancels the immediate run and leaves unsaved videos in the normal queue.
- **Prioritize** moves an item ahead of the regular rotation and respects download windows. Automatic-only runs remain limited to auto-start items. Full scheduled runs rotate all eligible pending items, including older backlog. Ignored items and unresolved errors stay out.
- Turn rotation off to restore auto-start first and then queue arrival order. Saved channel preferences remain available.

Under **Settings > Scheduling > Check subscriptions for new uploads**, choose a weekday and server time, twice weekly, daily, manual only, or a custom schedule. Save to change when subscriptions are checked. **Manual only** removes the automatic subscription check. You can still use **Rescan subscriptions** on Downloads. The existing queue, download window, and metadata refresh schedule are independent.

A less frequent scan still checks the configured number of recent videos, shorts and streams. A busy channel can publish more than that between checks. Increase the scan depth before a manual rescan to catch missed uploads.

## YouTube verification during a download window

If YouTube asks for sign-in verification, ChannelVault leaves the video queued and pauses new download starts. Downloads shows the retry time. A queue that pauses at 5:14 AM can resume once at about 5:44 AM, following the current channel order. A different channel may get the next turn.

If less than 30 minutes remain, the retry would land exactly at closing, or YouTube challenges the queue again, downloads wait for the next window. A stopped task or a changed window cancels its scheduled retry. If verification keeps happening, check your YouTube sign-in.

This applies to the download queue during a daily window. It does not reschedule subscription checks, retry private videos, or change sign-in settings. The pause is stored in Redis and expires at the end of the window.

## Restarting during a download

Keep the existing `/cache` mount when replacing the app container. ChannelVault stores the manual queue in `/cache/db.sqlite3`. Startup applies the database migration automatically. On the first upgrade, it imports the previous build's waiting list from Redis. The previous build's active video is included when its reservation or Activity data identifies a manual download.

After a restart, Jobs shows **Restored Download now after restart**. ChannelVault retries an interrupted manual video first, then the waiting selections in the last saved order. It skips removed or ignored videos and checks channel limits again. Recovery does not start the regular backlog. The downloader can reuse matching partial stream files when the source supports it. A transfer may restart from the beginning.

To test, start a longer video outside the daily window and select two more. Restart the app container with the same volumes. Confirm that the first video resumes or retries, the two waiting videos keep their order, and the regular queue stays paused.
