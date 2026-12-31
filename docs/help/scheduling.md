# Settings → Scheduling

All times use the server’s time zone. There are separate controls for finding new uploads, transferring videos and running maintenance.

## Set up overnight downloads

1. In **Download schedule**, choose **Daily window**. Enter **23:00** for Start and **07:00** for End.
2. Save and check **Saved schedule**. An earlier end time means the next day. The start and end must differ.
3. Under **Background tasks**, open **Check subscriptions for new uploads**. Choose a frequency and time, then save that task separately.
4. Check **Overview → Download history → Latest window** the next day.

The current transfer may finish after the window closes. New regular downloads wait. Metadata checks can continue. **Download now** requests selected items outside the window.

**Start only (cron)** replaces the daily window with a start trigger and no closing time. **Remove schedule** removes both the trigger and time restrictions. Check subscription autostart and channel rules before removing it.

## Background tasks

| Task | What it changes |
| --- | --- |
| Check subscriptions for new uploads | Discovers new items. The video transfer schedule still applies. |
| Refresh older metadata | Revisits existing records. **Refresh after (days)** controls eligibility. It does not discover new uploads. |
| Check thumbnails | Checks the library for missing artwork. |
| Back up the index | Writes an index ZIP. **Automatic backups to keep** controls rotation. Zero disables rotation, which can fill the cache disk. Media files need their own backup. |

Choose Daily, a weekday, Monday and Thursday, or a custom schedule. Custom fields use **minute, hour, weekday** in that order. Sunday is 0. For instance, `0 8 1,4` means Monday and Thursday at 08:00. **Manual only** removes the saved schedule and its task options when saved.

## Notifications

Choose the task, enter a private Apprise URL, then **Save**. **Test** can send a real notification to the configured destination. Verify delivery. **Delete** removes that destination. Do not paste notification URLs into issues or logs.

[Download order and retries](../channel-order.md) · [Processing schedule](processing.md) · [Check jobs](jobs.md)

[All help pages](README.md)
