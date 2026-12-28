#!/usr/bin/env bash
# Assemble the install kit from reviewed source and the scanned image digest.
set -euo pipefail
if [[ $# != 2 || ! $1 =~ ^sha256:[a-f0-9]{64}$ ]]; then
  echo "Usage: bash tools/package-release.sh sha256:<digest> <new-directory>" >&2
  exit 2
fi
digest=$1
mkdir -- "$2"
out=$(cd -- "$2" && pwd)
cd "$(dirname "$0")/.."
mkdir "$out/channelvault-install"
cp deploy.sh docker-compose.yml compose.storage.yaml compose.nvidia.yaml LICENSE "$out/channelvault-install/"
sed "s|^CHANNELVAULT_IMAGE=.*|CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault@$digest|" \
  .env.example > "$out/channelvault-install/.env.example"
cd "$out"
grep -Fxq "CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault@$digest" channelvault-install/.env.example
tar -czf channelvault-install.tar.gz channelvault-install
if command -v sha256sum >/dev/null; then
  sha256sum channelvault-install.tar.gz > SHA256SUMS
else
  shasum -a 256 channelvault-install.tar.gz > SHA256SUMS
fi
