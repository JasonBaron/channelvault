# ChannelVault UI Phase 1 test checklist

Target build `trial-1c53e3e06fa1`. Allow 10 to 15 minutes. Use an administrator account, a viewer account if available, and a phone or narrow browser window. Record the browser, role and failing step with a screenshot or job ID. Mark unavailable cases as untested.

## 1. Start page and navigation

- [ ] Hard-refresh the app. Confirm the build in the sidebar or footer. Open the site root in a browser with no saved preference. Overview should load and show recognizable library counts and storage.
- [ ] Open Settings → User. Choose Library under **Start page on this browser**. Reopen the site root and verify Library opens. Switch back to Overview and repeat. The preference belongs to this user on this browser.
- [ ] Click Library and Overview directly. Both should work regardless of the default. Open an old library link such as `/?page=2` and verify the page is retained. Check `/settings/?report=history` still opens Download history for an admin.
- [ ] Verify Settings opens User, Scheduling is available under Settings, and Schedule no longer appears separately in the sidebar. Check that the saved schedule and timezone are unchanged.
- [ ] Collapse the sidebar, refresh, navigate with icons, then expand it. Confirm the active section stays highlighted.

## 2. Layout and everyday use

- [ ] At the same desktop width, compare Library, Channels, a channel's About tab, Playlists, playlist details, Search, Downloads, Jobs, Media processing and Settings. Check that the main content lines up and the old oversized side margins are gone.
- [ ] Open and cancel **Add channel** and **Add playlist**. Neither action should subscribe or create anything. Try subscription filters, switch channel list sizes and playlist layouts, reload and check your choices.
- [ ] Switch Library views. Play a saved video, seek, return to Library, then reopen it. Check resume, search and navigation back to the channel.
- [ ] Repeat a few pages with a second theme. Check readable text, focus rings, active buttons and long titles. Restore your preferred theme.

## 3. Live activity and job links

- [ ] Outside the normal download window, select **Download now** on one longer video you want to keep. Confirm only that video starts. The regular queue should still show its next opening. If retrying a failed video, check the old failure is labeled **Previous attempt**.
- [ ] Compare Downloads, the sidebar Activity indicator and **Activity → View job log**. Confirm the correct run opens and progress advances. Compare percentage, speed and ETA for the same stream. A separate audio stream can start at zero.
- [ ] While the download runs, navigate between Channels, Playlists, Search and Settings. Wait a few seconds on each. No late banner should push the page down. Open Activity, then dismiss it with Escape or the close button. Verify page position and filters remain intact.
- [ ] On a channel's About page, choose **Reindex** for the channel only. Follow **View job log**. Check that the reindex and download have distinct IDs and that Activity lists both while they overlap. Check the equivalent links on a video and a non-custom playlist if available.
- [ ] In Jobs, pause updates and resume them. Verify the selected run stays selected and the transfer continues. Search the log and check that Save log exports the intended job after events arrive.
- [ ] After the download finishes, verify a completed job, a history entry and playable media in Library. Allow completion notices to expire. Activity should return to Idle once all tasks finish.

## 4. Mobile and permissions

- [ ] On a phone, open and close navigation, open Activity from the header and follow a job link. Check that long titles wrap or truncate without moving controls off-screen.
- [ ] Sign in as a viewer. Confirm browsing and playback work, with no admin job links, stop controls or reindex actions. Check the viewer's start-page choice does not overwrite the admin's.

Record any failures and untested checks before promotion. Channel download caps, permanent exclusion of deleted videos and playlist backfills are later phases. Do not delete a saved video to test them here.
