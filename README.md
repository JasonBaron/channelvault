# ChannelVault

A self-hosted media harvester and library.

ChannelVault is an independent fork of [Tube Archivist](https://github.com/tubearchivist/tubearchivist), focused on clearer configuration, usability, and Plex workflows. YouTube is currently the supported source; support for other media sources is a future direction, not an implemented feature.

## Current build

[![Build and scan](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml/badge.svg?branch=develop&event=push)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop)
[![Last successful publish](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2FJasonBaron%2Fchannelvault%2Factions%2Fworkflows%2Fchannelvault-ghcr.yml%2Fruns%3Fbranch%3Ddevelop%26event%3Dpush%26status%3Dsuccess%26per_page%3D1&query=%24.workflow_runs%5B0%5D.run_number&label=published%20run&prefix=%23&color=5865d5)](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop+is%3Asuccess)

Open the latest successful [publish run](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml?query=branch%3Adevelop+is%3Asuccess) for the exact image tag and digest. Match the `cv-…` tag to the build shown in the app footer. The Tube Archivist version beside it tracks the upstream code.

The workflow builds for Linux AMD64. It publishes a versioned image, scans it with Trivy and moves `develop` to the scanned digest if the scan succeeds with no critical findings. High findings appear in the run log for review. Check the run result before deploying a versioned tag.

## Why ChannelVault?

I've been using Tube Archivist for my own media library, and it does a lot of things really well. I appreciate the work that's gone into building it.

As my library has grown, I've found myself wanting more control over how downloads are queued, scheduled, and managed. I'd also like to simplify configuration, improve navigation, modernize the interface, and make it easier to organize and stream my media.

ChannelVault is my way of building on that foundation and exploring some of those ideas.

## Attribution and license

Built on the work of the Tube Archivist contributors. Original copyright notices and the [GPLv3 license](LICENSE) are retained.

See the [original Tube Archivist README](UPSTREAM_README.md) for more about the project and its contributors.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for fork policies and the preserved [upstream development instructions](UPSTREAM_CONTRIBUTING.md#development-environment) for the existing backend and frontend setup.

```bash
cd frontend
npm ci
npm run dev
```

The frontend requires the backend and its Redis and Elasticsearch services for application functionality.

## Compatibility and deployment

Existing API routes, configuration keys, `TA_*` environment variables, media paths, metadata namespaces, and database identifiers are retained for compatibility.

The included Compose file uses the upstream application image. To run ChannelVault, change the image for the `tubearchivist` service to `ghcr.io/jasonbaron/channelvault:develop` or paste the full image reference with its digest from a successful build. Keep your existing data mounts and back up your configuration before upgrading. You can also build locally with the included Dockerfile.

Set `TA_AUTO_UPDATE_YTDLP=release` to update yt-dlp to a stable release at startup or `nightly` to include prereleases. Leave it unset to use the bundled version. The value `true` does not enable updates.

Existing version values describe the inherited upstream baseline. Upstream release notices are labeled separately and are not ChannelVault update instructions. A ChannelVault release process and support for additional sources have not yet been established.
