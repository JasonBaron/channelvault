# Contributing to ChannelVault

ChannelVault is an independent fork maintained by Jason Baron. Coding agents are permitted under the policies in [AGENTS.md](AGENTS.md).

Keep changes focused, preserve existing data compatibility, and update documentation with user-visible changes. Retain original copyright notices and the GPLv3 license. Do not send fork-specific issues or support requests to Tube Archivist.

## Where to send changes

Create your feature or fix branch from the latest `develop` in JasonBaron/channelvault. Open the pull request against `develop` in this repository. If you work in a fork, check the base repository as well as the branch.

Only JasonBaron merges into `develop` and `main`, always through a pull request. The maintainer uses `main` for releases and maintainer changes. Pull requests from other authors targeting `main` are automatically redirected to `develop`, including Dependabot updates. PRs targeting other branches keep their selected base.

Changing the base does not rebase your commits. After a redirect, review **Files changed**, update your branch from `develop` and rerun checks as needed. If routing fails, choose `develop` manually or ask the maintainer to run **Route contributions to develop** from `main`.

## Development and validation

The inherited backend, frontend, Docker, and dependency setup is documented in [UPSTREAM_CONTRIBUTING.md](UPSTREAM_CONTRIBUTING.md#development-environment). Its contribution restrictions and upstream submission workflow do not govern this fork.

From `frontend/`, install dependencies with `npm ci`, run the development server with `npm run dev`, and validate changes with `npm run build` and `npm run lint`. Run the existing backend checks when changing backend behavior. Use isolated data for container testing.

Use the Node version in [frontend/.nvmrc](frontend/.nvmrc). Run `node --test tests/*.test.mjs` in `frontend/`. From the repository root, run `python -m pytest backend tools` with the development requirements installed and `bash tools/check-installer.sh` with Docker Compose, OpenSSL and jq. See the [release checklist](docs/release.md) for image verification.

The URL parser tests use fixed channel lookup responses by default. To verify current YouTube handle resolution with network access, run `CV_LIVE_CHANNEL_LOOKUPS=1 python -m pytest backend/common/tests/test_src/test_urlparser.py -k test_passing_parse`. This reads channel metadata without downloading media.
