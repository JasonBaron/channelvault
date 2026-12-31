# About and support

Check the footer for the running build ID. **About** links to project information. Before reporting an issue, confirm the browser is using the expected build and refresh after an update.

## Quick checks

| Symptom | Check first |
| --- | --- |
| The app does not open | On the Docker host, run `docker compose ps` from the installation folder. Check the port and [remote access](../install.md#using-another-computer). |
| Health passes but jobs do not start | Open `/api/ready/` on the same host. Check the worker, scheduler, database, cache, media, Redis and catalog results. |
| Startup keeps retrying | Check free space on Docker’s own disk, Elasticsearch data, cache and media mounts. Check the logs for shard recovery or disk watermark messages. Do not delete database files. |
| An action is missing | Check the account role, [experimental settings](application.md#snapshots-and-experimental-features) and whether a feature needs a saved item or an active job. |
| A run stops or looks stuck | Check [Jobs](jobs.md) for the last update, wait reason and retry time. |
| A player restarts at zero | Check [Watch history](library.md) and the link you followed. A timestamp may override the checkpoint. |

## Share a useful report

Include the build ID, browser and OS, installation method, steps, expected result, observed result and approximate time with time zone. For job failures include a redacted excerpt and run ID. Admins can [export anonymous performance totals](../monitoring.md).

Remove cookies, credentials, tokens, usernames, private URLs and personal media details. Avoid raw HAR files, full logs and environment files.

- [Ask for installation help or report a bug](https://github.com/JasonBaron/channelvault/issues/new/choose)
- [Report security issues privately](../../SECURITY.md)
- [Installation troubleshooting](../install.md#if-startup-stalls)

[All help pages](README.md)
