# Contributing to ChannelVault

ChannelVault is an independent fork maintained by Jason Baron. Coding agents are permitted under the policies in [AGENTS.md](AGENTS.md).

Keep changes focused, preserve existing data compatibility, and update documentation with user-visible changes. Retain original copyright notices and the GPLv3 license. Do not send fork-specific issues or support requests to Tube Archivist.

## Development and validation

The inherited backend, frontend, Docker, and dependency setup is documented in [UPSTREAM_CONTRIBUTING.md](UPSTREAM_CONTRIBUTING.md#development-environment). Its contribution restrictions and upstream submission workflow do not govern this fork.

From `frontend/`, install dependencies with `npm ci`, run the development server with `npm run dev`, and validate changes with `npm run build` and `npm run lint`. Run the existing backend checks when changing backend behavior. Use isolated data for container testing.

Use the Node version in [frontend/.nvmrc](frontend/.nvmrc). Run `node --test tests/*.test.mjs` in `frontend/`. From the repository root, run `python -m pytest backend tools` with the development requirements installed and `bash tools/check-installer.sh` with Docker Compose, OpenSSL and jq. See the [release checklist](docs/release.md) for image verification.

The URL parser tests use fixed channel lookup responses by default. To verify current YouTube handle resolution with network access, run `CV_LIVE_CHANNEL_LOOKUPS=1 python -m pytest backend/common/tests/test_src/test_urlparser.py -k test_passing_parse`. This reads channel metadata without downloading media.

## Updating Python dependencies

Edit direct requirements in `backend/requirements.txt` and `requirements-dev.txt`. For a source dependency, keep the archive URL pinned to a full reviewed commit. From the repository root, run `bash tools/lock-dependencies.sh` with uv, review the changed versions and hashes, then run `python -m pytest -q tools/test_help_and_locks.py`. Commit both lock files with their inputs. To refresh one transitive pin, pass `--upgrade-package NAME` to the script and review the resulting diff.

The Linux AMD64 app uses the Python 3.14 runtime lock. CI uses the development lock on Python 3.13 and 3.14. Installs require hashes and prefer wheels by policy. The exceptions are python-ldap, which needs system headers, and the two hashed source archives for the token provider and Celery Beat. The lock files cover resolved application packages. Build tools installed into isolated source builds and the optional yt-dlp updater have separate lifecycles.
