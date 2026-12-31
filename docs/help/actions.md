# Settings → Actions

These are administrator jobs. Check [Jobs](jobs.md) for the outcome after submitting a request. Avoid starting another copy while one is running.

## Import media files

1. Put a **copy** of an MP4, MKV or WebM file in the `import` directory under the app cache. End the filename with the video ID, for example `My video [abcdefghijk].mp4`.
   A matching metadata JSON file can also supply the ID. ChannelVault moves imported files and may convert them to MP4.
2. Choose **Prefer embedded metadata** to favor local information. **Ignore missing metadata errors** allows processing with incomplete details. Leave it off on a first attempt so problems are visible.
3. Select **Start import** and check the resulting item in Library. Try one file before a large import.

## Embed metadata into media files

**Start process** writes MP4 tags to existing files. This changes media on disk. Keep a separate copy of important files and allow space for temporary output. The [Application option](application.md#metadata-subtitles-and-comments) covers download-time embedding.

## ZIP file index backup and restore

**Start backup** creates an index export in `/cache/backup`. Large exports can take time. Wait for completion, then keep a copy outside the app. A catalog export does not contain the video library, accounts, settings or keys needed for a complete recovery.

**Restore** replaces catalog state. Stop jobs first, check the timestamp, source and filename, and test the archive on a disposable installation. Do not select an older backup merely to investigate a missing mount. [Upgrade and recovery precautions](../upgrade.md)

## Rescan filesystem

Use **Rescan filesystem** to preview new and missing items. Check the mounts before proceeding. Cancel if the preview shows a large unexpected change. Missing items stay in the catalog. The metadata options affect the import of discovered files.

## Takeout preview

If enabled in **Application → Experimental features**, follow the [Takeout guide](../takeout.md) to review an export before choosing what to import. Keep private account exports out of support requests.

[All help pages](README.md)
