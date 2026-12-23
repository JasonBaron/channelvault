# ChannelVault

A self-hosted media harvester and library.

ChannelVault is an independent fork of [Tube Archivist](https://github.com/tubearchivist/tubearchivist), focused on clearer configuration, usability, and Plex workflows. YouTube is currently the supported source; support for other media sources is a future direction, not an implemented feature.

## Builds

[![Build and scan](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml/badge.svg?branch=develop&event=push)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop)
[![Last successful publish](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2FJasonBaron%2Fchannelvault%2Factions%2Fworkflows%2Fchannelvault-ghcr.yml%2Fruns%3Fbranch%3Ddevelop%26event%3Dpush%26status%3Dsuccess%26per_page%3D1&query=%24.workflow_runs%5B0%5D.run_number&label=published%20run&prefix=%23&color=5865d5)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop+is%3Asuccess)
[![Sidebar preview](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml/badge.svg?branch=codex%2Fsidebar-layouts&event=push)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Acodex%2Fsidebar-layouts)

The first two badges track `develop`. The third tracks the sidebar preview. Both images target Linux AMD64.

| Image | When to use it |
| --- | --- |
| `ghcr.io/jasonbaron/channelvault:develop` | Follow the main development branch. Builds start with `cv-`. |
| `ghcr.io/jasonbaron/channelvault:sidebar` | Try the new navigation, search, dashboard and download history. Builds start with `sidebar-`. |

To keep a specific build, copy the full `ghcr.io/jasonbaron/channelvault@sha256:…` reference from the successful [publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) for your branch. Match the build ID in the footer to the run summary. The Tube Archivist version tracks the upstream baseline.

## Why ChannelVault?

I've been using Tube Archivist for my own media library, and it does a lot of things really well. I appreciate the work that's gone into building it.

As my library has grown, I've found myself wanting more control over how downloads are queued, scheduled, and managed. I'd also like to simplify configuration, improve navigation, modernize the interface, and make it easier to organize and stream my media.

ChannelVault is my way of building on that foundation and exploring some of those ideas.

## Install with Docker Compose

**Already running Tube Archivist or ChannelVault?** Back up your data first. Keep your existing stack, credentials, service names and mounts. Change only the application image in the `tubearchivist` service. In Portainer, edit that line in the existing stack. Avoid running two instances against the same data.

For a new install, start with [docker-compose.yml](docker-compose.yml). The sample uses the upstream Tube Archivist image. From the repository root, make a private copy outside the checkout.

```bash
mkdir -p "$HOME/channelvault-stack" &&
cp -n docker-compose.yml "$HOME/channelvault-stack/compose.yaml" &&
cd "$HOME/channelvault-stack" &&
chmod 600 compose.yaml &&
vi compose.yaml
```

1. Under `tubearchivist`, replace `image: bbilly1/tubearchivist` with `image: ghcr.io/jasonbaron/channelvault:develop` or the sidebar image above. Leave the Redis and Elasticsearch services in place.
2. Replace the sample passwords. Use different passwords for the app and Elasticsearch. Set the same Elasticsearch password in both services.
3. Set your address and time zone. Check where the volumes will live before downloading a large library.

| Setting | What to enter |
| --- | --- |
| `TA_HOST` | The address you open in a browser, including the scheme and any nonstandard port, such as `http://media.local:8000`. |
| `TA_USERNAME`, `TA_PASSWORD` | Initial administrator credentials. |
| `CHANNELVAULT_SECRET_KEY_FILE` or `CHANNELVAULT_SECRET_KEY` | Optional for ChannelVault builds. Use one source for a private, randomly generated Django signing key of at least 50 characters. |
| `TZ` | Your scheduling time zone, such as `America/New_York`. |
| `ES_URL`, `ELASTIC_PASSWORD` | Elasticsearch address and password. The sample uses `http://archivist-es:9200`. |
| `REDIS_CON` | Redis address. The sample uses `redis://archivist-redis:6379`. |
| `TA_AUTO_UPDATE_YTDLP` | Optional. Use `release` for stable updates at startup or `nightly` for prereleases. Leave unset for the bundled version. `true` does not enable updates. |

```bash
docker compose config --quiet &&
docker compose up -d &&
docker compose ps
```

ChannelVault creates `.channelvault-signing-key` in the persistent cache on first start unless you supply a key. Keep this owner-only file private and back it up with the database. If your cache does not support hard links or Unix permissions, set `CHANNELVAULT_SECRET_KEY_FILE` to a mounted secret. All workers must share the same key. A missing or invalid configured secret stops startup.

Upgrading from the password-derived key signs users out once and invalidates outstanding password reset links. Existing passwords still work.

Open your configured address once the app is healthy. You can also build the application locally with the [Dockerfile](Dockerfile).

## Start with one video

1. Sign in, open **Downloads**, choose **Add to download queue** and paste a YouTube link.
2. In **Settings → Application**, choose a quality preset. **Maximum quality** uses `bv*+ba/b`. **Custom** keeps the yt-dlp format and sort fields available. Channel overrides take priority.
3. Set a limit in Mbps or KiB/s, or test server speed and choose a percentage. The test averages two 25 MB downloads from Cloudflare. A 10% limit uses a tenth of the measured speed. Save the change. Actual YouTube speeds can vary.
4. Start the queue and check **Library** for playback. If a video lands in **Needs attention**, open its details and check account access before retrying.
5. Add subscriptions in **Channels** once the first download works.

### Overnight downloads

In **Settings → Scheduling**, choose **Daily window**, set both times and save. For example, 23:00 to 07:00 starts the queue at 11 PM each day. At 7 AM the current file can finish. New downloads, including manual requests, wait until the next opening. **Start only (cron)** sets a trigger without a closing time.

On the sidebar preview, sign in as an administrator and open **Settings → Dashboard → Download history** and choose **Latest window**. Use **Last 24 hours** to include attempts outside a window. A saved schedule alone does not create a history entry.

See the [library guide](docs/library.md) for search, caption matches, channel views and bulk deletion. You can also open the [sidebar demo](docs/demo/index.html) locally with sample data.

## Storage and upgrades

Existing API routes, configuration keys, `TA_*` environment variables, media paths, metadata namespaces, and database identifiers are retained for compatibility.

| Path inside the container | What to keep |
| --- | --- |
| `/youtube` | Your media library. |
| `/cache` | Includes `db.sqlite3`, artwork and temporary downloads. Keep this volume across upgrades. |
| `/usr/share/elasticsearch/data` | Elasticsearch indexes. Plan a separate snapshot and restore procedure. |
| `/data` in Redis | Redis persistence. Keep the volume when replacing containers. |

Before upgrading, record the running image digest, save your stack configuration securely and back up the data. Use SQLite's online backup API for a live database or stop the application before copying its database files. Test the backup on a separate copy with `PRAGMA integrity_check;`. A SQLite backup covers only that database. Keep an off-host copy and check migration compatibility before rolling back.

## Reading the security report

The workflow publishes a versioned image first. It moves the branch tag only after checks pass. Review the run summary before deploying a versioned image.

- Trivy checks OS and Python packages. Missing coverage, Critical findings or a failed setuptools check block promotion. High findings remain visible for review.
- The summary compares High and Critical findings with the previous successful push on the same branch when its report is available. The raw JSON is kept as a workflow artifact for 30 days.
- For [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf), pip can list setuptools 70.3.0 for a bundled subset. The workflow checks both Python environments for the affected code before reporting that finding separately. The original report stays intact.

## Troubleshooting

- **App won't open.** Check `docker compose ps` and `docker compose logs --tail 100 tubearchivist archivist-es archivist-redis` with the sample service names. Verify `TA_HOST`, the published port and `/api/health/`.
- **Downloads are waiting.** Check the saved window, time zone and queue filters. An empty **Ready** list can mean the remaining videos need attention.
- **Write or indexing errors.** Check free space and permissions on the cache, media and Elasticsearch mounts separately. A large media pool won't help if the cache disk is full. Check the [upstream host setup notes](UPSTREAM_README.md#vmmax_map_count) if Elasticsearch reports a map count error.
- **Old interface after an update.** Check the running image and footer build ID against your selected branch, then refresh the browser.

## Integrations and plans

The [browser extension](https://github.com/tubearchivist/browser-extension), [Plex integration](https://github.com/tubearchivist/tubearchivist-plex) and [Jellyfin plugin](https://github.com/tubearchivist/tubearchivist-jf-plugin) are separate Tube Archivist projects. Check compatibility with your build before relying on them.

On the sidebar preview, you can choose audio only for a channel, export an audio track from a saved video, and scan for exact duplicates. The [library guide](docs/library.md) covers quality presets, export limits and the lossless compression sample test. Scans leave the library unchanged. Re-encoding for smaller files can reduce quality.

Future work includes clearer access and retry messages, better Plex matching, podcast feeds, generated captions and optional tagging.

## Attribution and license

Built on the work of the Tube Archivist contributors. Original copyright notices and the [GPLv3 license](LICENSE) are retained.

See the [original Tube Archivist README](UPSTREAM_README.md) for more about the project and its contributors.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for fork policies and the preserved [upstream development instructions](UPSTREAM_CONTRIBUTING.md#development-environment) for the existing backend and frontend setup. Use the Node version in [frontend/.nvmrc](frontend/.nvmrc).

```bash
cd frontend
npm ci --include=optional
npm run dev
```

The frontend requires the backend and its Redis and Elasticsearch services for application functionality.
