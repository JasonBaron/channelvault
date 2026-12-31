# First download and scheduling

[Help by page](help/README.md) · [All application settings](help/application.md) · [Troubleshooting](help/support.md)

## Start with one video

1. Open **Overview → Download videos** and paste one YouTube link.
2. Click **Download now** to start it outside your usual schedule. This does not subscribe you to the channel.
3. Check **Downloads** for progress and open **Library** to play it. If the video lands in **Needs attention**, check account access before retrying.

For a full channel, choose **Download channel**. A scan can add many videos to the queue.

### Optional download settings

In **Settings → Application**, choose a quality preset. **Maximum quality** uses `bv*+ba/b`. **Custom** keeps the yt-dlp format and sort fields available. Channel overrides take priority.

Set a bandwidth limit in Mbps or KiB/s, or test server speed and choose a percentage. The test averages two 25 MB downloads from Cloudflare. Actual YouTube speeds can vary.

### Overnight downloads

In **Settings → Scheduling**, choose **Daily window**, set both times and save. For example, 23:00 to 07:00 starts the queue at 11 PM each day. At 7 AM the current file can finish. New queue downloads wait until the next opening. **Download now** runs only the selected video outside the window. **Start only (cron)** sets a trigger without a closing time.

To see what ran overnight, open **Overview → Download history** as an administrator and choose **Latest window**. **Last 24 hours** also includes manual attempts outside that window.

Under **Downloads → Download order**, turn on **Rotate channels** to give channels of the same priority a turn. Each channel can start with its newest or oldest videos. To check for new uploads less often, open **Settings → Scheduling → Check subscriptions for new uploads**. The download window stays the same.

See the [library guide](../docs/library.md) for search, caption matches, channel views and bulk deletion. You can also open the [sidebar demo](../docs/demo/index.html) locally with sample data.

## Troubleshooting

- **App won't open.** Check `docker compose ps` and `docker compose logs --tail 100`. Verify `CV_HOST` (formerly `TA_HOST`), the published port and `/api/health/`.
- **Downloads are waiting.** Check the saved window, time zone and queue filters. An empty **Ready** list can mean the remaining videos need attention.
- **YouTube asks for verification.** The video stays queued. During a daily window, ChannelVault waits 30 minutes and resumes once if the window is still open. A second challenge pauses downloads until the next window. [See how retries work](../docs/channel-order.md#youtube-verification-during-a-download-window).
- **Write or indexing errors.** Check free space and permissions on the cache, media and Elasticsearch mounts separately. A large media pool won't help if the cache disk is full. Check the [host setup notes](install.md) if Elasticsearch reports a map count error.
- **Old interface after an update.** Check the running image and footer build ID against your selected branch, then refresh the browser.

## Media and integrations

For a podcast channel, choose **Audio only (AAC)** before downloading. To keep the video and get a separate audio file, use **Download audio** on a saved video. See the [library guide](../docs/library.md) for formats and export limits.

The storage scan looks for identical files and tests compression on small samples. It leaves originals untouched. The sample results cannot predict savings across your library. Copying existing streams can preserve quality. Re-encoding video to make it smaller can reduce quality.

ChannelVault includes an optional [Plex sync command](../docs/plex.md) for ordered playlist export and personal playback imports. It starts with a preview. Scheduled playback imports are off by default.

The [browser extension](https://github.com/tubearchivist/browser-extension), [Plex integration](https://github.com/tubearchivist/tubearchivist-plex) and [Jellyfin plugin](https://github.com/tubearchivist/tubearchivist-jf-plugin) are separate Tube Archivist projects. Check compatibility with your build before relying on them.

### Experiments and plans

Administrators can enable the YouTube history and playlist preview or lossy compression trials under **Settings → Application → Experimental features**. Both are off by default. Compression trials use temporary clips and leave the original video in place.

The [roadmap](../ROADMAP.md) covers proposed work on Plex matching, podcast feeds, generated captions, tagging and additional media sources.
