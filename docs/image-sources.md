# Switching image sources

Use one running stack. Keep your service names, mounts, credentials, signing key, GPU configuration and network settings. Before switching, back up the database and persistent cache, record the current image reference and image ID, and wait for workers to finish.

## Choose an image

| GHCR tag | What it follows |
| --- | --- |
| `:latest` or `:main` | The last main build that passed both installers and recovery checks. This tag can move during the alpha. |
| `:nightly` or `:develop` | Verified `develop` builds. Updated on successful pushes, with no timer. |
| `:cv-76.1-1bee9cb72b98` | Example of a specific build. For exact identity use its `@sha256:…` digest. |

In either installer, set `CHANNELVAULT_IMAGE` to the full image reference in `.env`. For a moving tag, explicitly pull before recreating the app. See [upgrade checks](upgrade.md) first. A tag change alone does not restart a container.


- **GHCR**. Copy the full image digest from a successful publish run for your commit. Check the test and security jobs and review the Trivy report. Pull that digest on the target Docker engine. With the default pull policy, a cached tag can stay on an older build.
- **Local**. Build the reviewed commit with the repository Dockerfile on the target engine through Portainer. Use the first 12 characters of the commit for `CV_REVISION`, tag the image `channelvault-local:trial-<CV_REVISION>`, set the build argument `CHANNELVAULT_BUILD=trial-<CV_REVISION>` and label `org.opencontainers.image.revision` with the full commit. Keep each tag attached to one image ID. Local tags exist only on that engine.

## Validate before updating

Check the image revision and ID on the target engine. For local iterations with unchanged dependencies and base images, you can skip a repeat scan. After dependency or base image changes, compare the candidate and running images with the same current Trivy database. The GHCR workflow scans each release before publication. Review critical, changed high and fixable high findings before deploying. A local build and a published build can have different IDs even at the same commit.

[compose.portainer.yaml](../compose.portainer.yaml) runs a disposable check on a local build. Set `CV_REVISION` first. The check runs without network access or library mounts. A successful check exits with code 0. It does not run the app, exercise migrations or schedule downloads. Keep automatic updates off for manual testing.

## Update the existing stack

In the sample stack, set these two values in Portainer's stack variables or in your private Compose `.env` file.

| Source | `CHANNELVAULT_IMAGE` | `CHANNELVAULT_PULL_POLICY` |
| --- | --- | --- |
| Local | Exact local tag from the build | `never` |
| GHCR | Full digest from the publish run | `missing` |

For an existing editor stack with a literal `image:` line, change that reference under `tubearchivist`. Check for a conflicting pull policy. Disable forced pulls when using a local image. Keep Redis and Elasticsearch as they are. The NVIDIA overlay also requires `CHANNELVAULT_IMAGE` to be set explicitly.

After updating, verify the running image ID, application health, worker response and playback. If you need to go back, use the previous reference and matching pull policy. Check database compatibility first. Switching images does not undo migrations.
