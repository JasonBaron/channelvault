# Finding and managing media

Search looks for video titles, channel names, playlists and words in indexed captions. Use Videos to include tags and categories, narrow by channel or duration, or change the sort order. Spoken words opens a match at the timestamp shown. A video without indexed captions can still turn up by title.

Exact phrase uses Elasticsearch to look for adjacent terms in order. Its analyzer can normalize words and punctuation. Caption matches are limited to one indexed passage. The results show up to 30 library hits and 30 caption matches. Choose a specific tab to search that category separately. Advanced search syntax is still available, including `video:rain channel:earth` and `full:rain lang:en`.

Channels supports Cards, Large list and Compact. The browser remembers your preferred list size for your account. Compact hides banners and keeps avatars.

## Removing videos

Select videos, choose Delete and review the titles and IDs. If you have selections outside the current list, clear them first. Deleting from a playlist also removes the video from the library for everyone. Cancel leaves your selection intact.

After confirmation, files are deleted one at a time. The first unconfirmed request stops the batch. Earlier deletions cannot be rolled back. Check the library before retrying.

In Application settings, turn on automatic deletion only if you want to remove watched videos permanently. The day count starts from when the video was watched. Older videos may already qualify. Turning the global setting off leaves individual channel rules in effect.

## Download history

On the sidebar preview, administrators can use Settings → Dashboard → Download history to review the latest overnight window or a time range. History records queue attempts separately from the current queue. A retry can produce another entry for the same video.

## Ideas for later

- Include overnight results in existing Apprise notifications.
- Generate timed transcripts when captions are missing. Keep the source, language and timestamps, and distinguish generated tags from creator tags. Keep transcoding optional.
- Offer audio-only channel subscriptions, audio extraction and podcast feeds.
- Use provider and source ID together when adding other services. Keep artwork roles separate for avatars, banners and TV art.
- Validate Plex library matching, browser extension compatibility and Jellyfin metadata. Evaluate [Unraid templates](https://github.com/tubearchivist/unraid-templates) separately from the application image.
