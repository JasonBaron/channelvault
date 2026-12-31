#!/usr/bin/env bash
# Run from the repository root with uv. Output files are reviewed before commit.
set -euo pipefail
cd "$(dirname "$0")/.."
compile() {
  uv pip compile --python-platform x86_64-unknown-linux-gnu --python-version "$1" \
    --generate-hashes --no-header --no-annotate --quiet -o "$2" "${@:3}"
}
compile 3.14 requirements/runtime.lock backend/requirements.txt "$@"
# The two CI interpreters share the runtime pins. Check both in Actions.
compile 3.13 requirements/ci.lock requirements-dev.txt -c requirements/runtime.lock "$@"
