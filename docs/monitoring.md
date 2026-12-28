# Local performance monitoring

Open **Settings → Application → Performance monitoring** as an administrator. All switches start off and apply to the instance. Use **Refresh** to get the latest counts.

| Switch | What it records |
| --- | --- |
| API requests | Authenticated request count, mean response preparation time, requests taking at least a second and HTTP 5xx responses. Health, notification polling and monitoring endpoints are excluded. |
| Browser performance | Full page loads, time to first byte, load time and uncaught script error counts. Client-side route changes do not count as page loads. |
| Player performance | Time from play or resume to playing, buffering events outside seeking, media errors and possible overlaps. |

An overlap means another unmuted, unpaused media element with volume above zero was in the same document when playback started. This cannot detect detached players, another tab or whether a speaker produced sound. The Chrome regression test checks detached players and tab handoff separately.

## Keep or clear data

The default is 24 hourly buckets including the current UTC hour. Choose the current hour, 6, 12 or 24 hours, or 3, 7, 14 or 30 days. Buckets expire on hour boundaries. For example, a sample taken at 10:50 with **Current hour** selected expires at 11:00. Shortening retention deletes older counters immediately after confirmation. Extending it preserves surviving buckets only.

Switching off stops new samples on the server. Other open tabs refresh preferences within a minute while active. **Clear counters** removes the live totals for all users and preserves preferences. Switch monitoring off first to keep counters empty.

Settings and counters use the existing Redis instance. Backups can retain earlier values independently. Monitoring is best effort. Browser samples come from signed-in clients and may be missing, blocked or inaccurate. Never use them for auditing, billing or access decisions.

## Share a test result

1. Enable the relevant switches, clear counters if desired and reload the test page.
2. Reproduce the problem. Return to the panel and select **Refresh**.
3. Leave **Anonymize for sharing** checked and choose **Export JSON**. Review the file before attaching it to an issue.

The default file contains the format, retention window and aggregate numeric counts and duration sums in milliseconds. Unchecking anonymization adds the build identifier and export timestamp. A small sample can still reveal activity. Neither mode includes raw logs, video identifiers, titles, names, URLs, IP addresses, headers, tokens, screenshots or session recordings. Nothing is uploaded automatically. Existing server and proxy access logs are separate.

For a suspected security issue use the [private reporting process](../SECURITY.md).

## See current playback and server load

As an administrator, expand **Overview → Live server stats**. The panel reads Linux container counters every five seconds while visible. CPU uses 100% per core. Memory includes cache. Outbound traffic includes all non-loopback app traffic, so expect bursts as players fill their buffers. CPU and traffic need two readings. Missing cgroup v2 metrics appear as unavailable. The five-minute charts live only in the open panel and stay out of exports.

With **Player performance** enabled, each tab with playing media sends one anonymous pulse every ten seconds. **Playing now** estimates active tabs from the last completed ten-second window. Allow up to 20 seconds after starting or stopping. Timing jitter, mobile background throttling and buffering can affect counts. Redis drops pulses within 20 seconds. No viewer, media or tab identifier is sent in the payload. Plex sessions remain separate.
