#!/usr/bin/env bash
# Exercise the actual release archive offline, without starting containers.
set -euo pipefail
cd "$(dirname "$0")/.."
unset COMPOSE_FILE COMPOSE_PROJECT_NAME CHANNELVAULT_IMAGE CHANNELVAULT_MEDIA
unset CHANNELVAULT_PULL_POLICY CHANNELVAULT_BIND CHANNELVAULT_PORT TA_HOST
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
digest="sha256:$(printf '%064d' 1)"
bash tools/package-release.sh "$digest" "$work/bundle"
cd "$work"
if command -v sha256sum >/dev/null; then
  (cd bundle && sha256sum -c SHA256SUMS)
else
  (cd bundle && shasum -a 256 -c SHA256SUMS)
fi
tar -xzf bundle/channelvault-install.tar.gz
bash channelvault-install/deploy.sh init trial
if bash channelvault-install/deploy.sh init trial 2>/dev/null; then
  echo "Initializer unexpectedly accepted an existing directory." >&2
  exit 1
fi
cd trial
test -s secrets/admin_password && test -s secrets/elastic_password || exit 1
! cmp -s secrets/admin_password secrets/elastic_password || exit 1
test -z "$(find secrets -type f ! -perm 0400 -print)"
docker compose config --format json | jq -e --arg digest "$digest" '
  .services as $s |
  ($s.tubearchivist.image == ("ghcr.io/jasonbaron/channelvault@" + $digest)) and
  ($s.tubearchivist.ports[0].host_ip == "127.0.0.1") and
  (($s["archivist-redis"].ports // []) == []) and
  (($s["archivist-es"].ports // []) == []) and
  ($s.tubearchivist.environment.TA_PASSWORD_FILE == "/run/secrets/admin_password") and
  ($s["archivist-es"].environment.ELASTIC_PASSWORD_FILE == $s.tubearchivist.environment.ELASTIC_PASSWORD_FILE) and
  (all($s[]; .environment.TA_PASSWORD == null and .environment.ELASTIC_PASSWORD == null)) and
  (all($s.tubearchivist.volumes[]; .type == "volume"))
' >/dev/null
mkdir media
export CHANNELVAULT_MEDIA="$PWD/media"
export COMPOSE_FILE=docker-compose.yml:compose.storage.yaml
docker compose config --format json | jq -e '
  .services.tubearchivist.volumes |
  (map(select(.target == "/cache" and .type == "volume")) | length == 1) and
  (map(select(.target == "/youtube")) | length == 1 and
    .[0].type == "bind" and .[0].bind.create_host_path != true)
' >/dev/null
echo 'Installer, secrets, digest, default volumes and storage overlay passed.'
