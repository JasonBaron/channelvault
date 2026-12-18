# Preview YouTube history and playlists

Use [Google Takeout](https://takeout.google.com/) to export YouTube history and playlists. Choose JSON for history if available. Unzip the export locally.

As an admin, open **Settings > User > Watch history & playlists** and choose the extracted watch-history.json or watch-history.html and individual playlist CSVs. Select multiple files together. Use fewer than 100 MiB per batch. The CSV reader expects an English Video ID header. A playlist index alone has no video rows.

The browser compares video IDs with a read-only snapshot of the server library and queue. The export stays in memory in your browser. Clear the preview to release the selected rows.

- Watched reflects the current shared library flag. Saved means the video is in your library without that flag.
- Queued includes pending entries that may need attention. Ignored items stay ignored.
- Missing means there is no matching ID in this snapshot. It says nothing about YouTube availability.
- History groups repeated plays by ID. JSON can include titles and dates. HTML support is limited to recognizable video links.
- Playlists retain file order and repeat positions. Entries without a usable ID are counted separately when present.

Previewing never creates playlists, changes progress, downloads media or triggers cleanup. A play event alone cannot establish completion. The lookup rejects partial results and supports up to 250,000 records in each index. Refresh the preview after library updates.
