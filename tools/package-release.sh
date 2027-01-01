#!/usr/bin/env bash
# Assemble the install kit from reviewed source and the scanned image digest.
set -euo pipefail
if [[ $# != 3 || ! $1 =~ ^sha256:[a-f0-9]{64}$ || ! $3 =~ ^sha256:[a-f0-9]{64}$ || $1 == "$3" ]]; then
  echo "Usage: bash tools/package-release.sh sha256:<app> <new-directory> sha256:<redis>" >&2
  exit 2
fi
app="ghcr.io/jasonbaron/channelvault@$1"
redis="ghcr.io/jasonbaron/channelvault@$3"
mkdir -- "$2"
out=$(cd -- "$2" && pwd)
cd "$(dirname "$0")/.."
mkdir -p "$out/channelvault-install/quickstart"
cp deploy.sh docker-compose.yml compose.storage.yaml compose.nvidia.yaml LICENSE "$out/channelvault-install/"
cp quickstart/compose.yaml "$out/channelvault-install/quickstart/"
for dir in . quickstart; do
  target="$out/channelvault-install/$dir/.env.example"
  sed -e "s|^CHANNELVAULT_IMAGE=.*|CHANNELVAULT_IMAGE=$app|" \
      -e "s|^CHANNELVAULT_REDIS_IMAGE=.*|CHANNELVAULT_REDIS_IMAGE=$redis|" \
      "$dir/.env.example" > "$target"
  grep -Fxq "CHANNELVAULT_IMAGE=$app" "$target"
  grep -Fxq "CHANNELVAULT_REDIS_IMAGE=$redis" "$target"
done
cd "$out"
tar -czf channelvault-install.tar.gz channelvault-install
if command -v sha256sum >/dev/null; then
  sha256sum channelvault-install.tar.gz > SHA256SUMS
else
  shasum -a 256 channelvault-install.tar.gz > SHA256SUMS
fi
