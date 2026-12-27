# ChannelVault

A self-hosted media harvester and library.

ChannelVault is an independent fork of [Tube Archivist](https://github.com/tubearchivist/tubearchivist), focused on clearer configuration, usability, and Plex workflows. YouTube is currently the supported source; support for other media sources is a future direction, not an implemented feature.

[See ChannelVault screenshots](SHOWCASE.MD) · [Roadmap](ROADMAP.md)

## Builds

[![Build and scan](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml/badge.svg?branch=develop&event=push)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop)
[![Last successful publish](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2FJasonBaron%2Fchannelvault%2Factions%2Fworkflows%2Fchannelvault-ghcr.yml%2Fruns%3Fbranch%3Ddevelop%26event%3Dpush%26status%3Dsuccess%26per_page%3D1&query=%24.workflow_runs%5B0%5D.run_number&label=published%20run&prefix=%23&color=5865d5)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop+is%3Asuccess)

GitHub Actions builds Linux AMD64 images on pushes to `develop`. Check the [publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) for the build ID, digest and Trivy report. Match the build ID to the footer in ChannelVault.

| Source | Application image | When to use it |
| --- | --- | --- |
| GHCR | `ghcr.io/jasonbaron/channelvault:develop` | New installs following the development branch |
| GHCR, pinned | `ghcr.io/jasonbaron/channelvault@sha256:…` | Repeatable deployments using the complete digest from a successful run |
| Local Portainer build | `channelvault-local:trial-<12-character-commit>` | Testing on the Docker engine that built the image |

The `codex/portainer-trial` branch runs checks without publishing. Building an image and updating a running stack are separate steps. See [Switching image sources](docs/image-sources.md) for validation and rollback.

## Why ChannelVault?

I started with Tube Archivist because it made it easy to keep a local video library. As the queue grew, I wanted to choose which channels go first, limit downloads to overnight hours and see what finished in the morning.

ChannelVault adds those controls, a sidebar for browsing and a way to [search inside indexed captions](docs/library.md). You can also [set a different download order for each channel](docs/channel-order.md).

## Install with Docker Compose

**Already running Tube Archivist or ChannelVault?** Back up your data first. Keep your existing stack, credentials, service names and mounts. Change only the application image in the `tubearchivist` service. In Portainer, edit that line in the existing stack. Avoid running two instances against the same data.

For a new install, start with [docker-compose.yml](docker-compose.yml). The sample uses ChannelVault from GHCR and the [official Elasticsearch image](https://www.docker.elastic.co/r/elasticsearch/elasticsearch) pinned to 9.5.5. For an existing cluster, match its running version before changing registries. Plan version upgrades separately and verify a restorable snapshot first. From the repository root, make a private copy outside the checkout.

```bash
mkdir -p "$HOME/channelvault-stack" &&
cp -n docker-compose.yml "$HOME/channelvault-stack/compose.yaml" &&
cd "$HOME/channelvault-stack" &&
chmod 600 compose.yaml &&
vi compose.yaml
```

1. Keep the default image or set `CHANNELVAULT_IMAGE` in your private Compose `.env` file. Leave Redis and Elasticsearch in place.
2. Replace the sample passwords. Use different passwords for the app and Elasticsearch. Set the same Elasticsearch password in both services.
3. Set your address and time zone. Check where the volumes will live before downloading a large library.

| Setting | What to enter |
| --- | --- |
| `CHANNELVAULT_IMAGE`, `CHANNELVAULT_PULL_POLICY` | Compose settings. Defaults are `ghcr.io/jasonbaron/channelvault:develop` and `missing`. Use `never` for an already loaded local build. |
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

In **Settings → Scheduling**, choose **Daily window**, set both times and save. For example, 23:00 to 07:00 starts the queue at 11 PM each day. At 7 AM the current file can finish. New queue downloads wait until the next opening. **Download now** runs only the selected video outside the window. **Start only (cron)** sets a trigger without a closing time.

To see what ran overnight, open **Overview → Download history** as an administrator and choose **Latest window**. **Last 24 hours** also includes manual attempts outside that window.

Under **Downloads → Download order**, turn on **Rotate channels** to give channels of the same priority a turn. Each channel can start with its newest or oldest videos. To check for new uploads less often, open **Settings → Scheduling → Check subscriptions for new uploads**. The download window stays the same.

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

For a suspected vulnerability, follow the [security policy](SECURITY.md) and report it privately.

[Dependabot](.github/dependabot.yml) checks Python, frontend packages, GitHub Actions, Docker and Compose weekly on Mondays. Review the proposed changes and CI results before merging.

The two alerts for [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) share one Pillow 13.0.0 pin. `requirements-dev.txt` includes `backend/requirements.txt`. As of December 27, 2026, GitHub lists no patched version. The review found no direct use of the affected `ImageMath` operations in ChannelVault. Keep both alerts open until a fix is available, then update the backend pin and retest both environments.

The workflow scans the local Linux AMD64 image before pushing a versioned tag to GHCR. It verifies the published image against the scanned image ID before moving the branch tag. Review the run summary before deploying.

- Trivy checks OS and Python packages. Missing coverage, Critical findings or a failed setuptools check block publication. High findings remain visible for review.
- The summary compares High and Critical findings with the previous successful push on the same branch when its report is available. The raw JSON is kept as a workflow artifact for 30 days.
- For [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf), pip can list setuptools 70.3.0 for a bundled subset. The workflow checks both Python environments for the affected code before reporting that finding separately. The original report stays intact.

## Troubleshooting

- **App won't open.** Check `docker compose ps` and `docker compose logs --tail 100 tubearchivist archivist-es archivist-redis` with the sample service names. Verify `TA_HOST`, the published port and `/api/health/`.
- **Downloads are waiting.** Check the saved window, time zone and queue filters. An empty **Ready** list can mean the remaining videos need attention.
- **YouTube asks for verification.** The video stays queued. During a daily window, ChannelVault waits 30 minutes and resumes once if the window is still open. A second challenge pauses downloads until the next window. [See how retries work](docs/channel-order.md#youtube-verification-during-a-download-window).
- **Write or indexing errors.** Check free space and permissions on the cache, media and Elasticsearch mounts separately. A large media pool won't help if the cache disk is full. Check the [upstream host setup notes](UPSTREAM_README.md#vmmax_map_count) if Elasticsearch reports a map count error.
- **Old interface after an update.** Check the running image and footer build ID against your selected branch, then refresh the browser.

## Media and integrations

For a podcast channel, choose **Audio only (AAC)** before downloading. To keep the video and get a separate audio file, use **Download audio** on a saved video. See the [library guide](docs/library.md) for formats and export limits.

The storage scan looks for identical files and tests compression on small samples. It leaves originals untouched. The sample results cannot predict savings across your library. Copying existing streams can preserve quality. Re-encoding video to make it smaller can reduce quality.

ChannelVault includes an optional [Plex sync command](docs/plex.md) for ordered playlist export and personal playback imports. It starts with a preview. Scheduled playback imports are off by default.

The [browser extension](https://github.com/tubearchivist/browser-extension), [Plex integration](https://github.com/tubearchivist/tubearchivist-plex) and [Jellyfin plugin](https://github.com/tubearchivist/tubearchivist-jf-plugin) are separate Tube Archivist projects. Check compatibility with your build before relying on them.

### Experiments and plans

Administrators can enable the YouTube history and playlist preview or lossy compression trials under **Settings → Application → Experimental features**. Both are off by default. Compression trials use temporary clips and leave the original video in place.

The [roadmap](ROADMAP.md) covers proposed work on Plex matching, podcast feeds, generated captions, tagging and additional media sources.

## Support development

ChannelVault is part of **JeTreL Labs**, alongside [Scriberr](https://github.com/JasonBaron/Scriberr), [RustyBox](https://github.com/JasonBaron/RustyBox) and my backup tools. Open **About → JeTreL Labs** in the app to explore the projects. You can help by [reporting a reproducible bug or improving the docs](CONTRIBUTING.md).

Support is voluntary. All features are available to everyone. The GitHub Sponsor button currently supports [Tube Archivist’s maintainer](UPSTREAM_README.md#donate).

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
