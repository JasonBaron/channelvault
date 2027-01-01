#!/usr/bin/env bash
# Exercise the actual release archive offline, without starting containers.
set -euo pipefail
cd "$(dirname "$0")/.."
unset COMPOSE_FILE COMPOSE_PROJECT_NAME CHANNELVAULT_REDIS_IMAGE CHANNELVAULT_IMAGE CHANNELVAULT_MEDIA
unset CHANNELVAULT_PULL_POLICY CHANNELVAULT_BIND CHANNELVAULT_PORT TA_HOST TA_USERNAME CV_HOST CV_USERNAME
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# Exercise the two-file download separately from the file-secret kit.
mkdir "$work/quick"
cp quickstart/compose.yaml "$work/quick/"
cp quickstart/.env.example "$work/quick/.env"
(
  cd "$work/quick"
  unset COMPOSE_ENV_FILES TA_PASSWORD CV_PASSWORD DATABASE_PASSWORD VIDEO_FOLDER BIND_IP HOST_PORT
  if docker compose config --quiet 2>/dev/null; then
    echo "Quick start accepted unset passwords." >&2
    exit 1
  fi
  export DATABASE_PASSWORD CV_PASSWORD
  DATABASE_PASSWORD=$(openssl rand -hex 24)
  CV_PASSWORD=$(openssl rand -hex 24)
  check_quick() {
    docker compose config --format json | jq -e '
      .services as $s |
      ($s.channelvault.image == (env.CHANNELVAULT_IMAGE // "ghcr.io/jasonbaron/channelvault:latest")) and
      ($s.channelvault.ports[0].host_ip == "127.0.0.1") and
      (($s.redis.ports // []) == []) and (($s.elasticsearch.ports // []) == []) and
      ($s.channelvault.environment.CV_PASSWORD == (env.CV_PASSWORD // env.TA_PASSWORD)) and
      ($s.channelvault.environment.CV_USERNAME == (env.CV_USERNAME // env.TA_USERNAME // "admin")) and
      ($s.channelvault.environment.CV_HOST == (env.CV_HOST // env.TA_HOST // "http://localhost:8000")) and
      ($s.channelvault.environment.ELASTIC_PASSWORD == $s.elasticsearch.environment.ELASTIC_PASSWORD) and
      (any($s.channelvault.volumes[]; .target == "/youtube" and .type == "bind" and .bind.create_host_path != true))
    ' >/dev/null
  }
  check_quick
  docker compose config --format json |
    jq -er '.services | .redis.image, .elasticsearch.image' > "$work/quick-images"
  export CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault:nightly
  check_quick
  export CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault@sha256:$(printf '%064d' 1)
  check_quick
  unset CHANNELVAULT_IMAGE
  export CV_USERNAME=tester CV_HOST=http://localhost:8100
  check_quick
  export TA_PASSWORD="$CV_PASSWORD" TA_USERNAME=legacy TA_HOST=http://localhost:8200
  unset CV_PASSWORD CV_USERNAME CV_HOST
  sed '/^CV_/d' .env > legacy.env
  mv legacy.env .env
  check_quick
)
digest="sha256:$(printf '%064d' 1)"
redis_digest="sha256:$(printf '%064d' 2)"
bash tools/package-release.sh "$digest" "$work/bundle" "$redis_digest"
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
[[ -s secrets/admin_password && -s secrets/elastic_password ]] || exit 1
! cmp -s secrets/admin_password secrets/elastic_password || exit 1
[[ -z "$(find secrets -type f ! -perm 0400 -print)" ]]
docker compose config --format json | jq -e --arg digest "$digest" '
  .services as $s |
  ($s.tubearchivist.image == ("ghcr.io/jasonbaron/channelvault@" + $digest)) and
  ($s.tubearchivist.ports[0].host_ip == "127.0.0.1") and
  (($s["archivist-redis"].ports // []) == []) and
  (($s["archivist-es"].ports // []) == []) and
  ($s.tubearchivist.environment.CV_PASSWORD_FILE == "/run/secrets/admin_password") and
  ($s["archivist-es"].environment.ELASTIC_PASSWORD_FILE == $s.tubearchivist.environment.ELASTIC_PASSWORD_FILE) and
  (all($s[]; .environment.TA_PASSWORD == null and .environment.CV_PASSWORD == null and .environment.ELASTIC_PASSWORD == null)) and
  (all($s.tubearchivist.volumes[]; .type == "volume"))
' >/dev/null
# Both install paths must ship the same reviewed companion images.
docker compose config --format json |
  jq -er '.services | .["archivist-redis"].image, .["archivist-es"].image' > "$work/kit-images"
test "$(head -1 "$work/kit-images")" = "ghcr.io/jasonbaron/channelvault@$redis_digest"
test "$(tail -1 "$work/kit-images")" = "docker.elastic.co/elasticsearch/elasticsearch-wolfi:9.5.9@sha256:e619bba7e93296a406128990996c4fb19d50fd00398f0df415093483204c618f"
test "$(tail -1 "$work/quick-images")" = "$(tail -1 "$work/kit-images")"
(
  cd ../channelvault-install/quickstart
  export DATABASE_PASSWORD CV_PASSWORD
  DATABASE_PASSWORD=$(openssl rand -hex 24)
  CV_PASSWORD=$(openssl rand -hex 24)
  docker compose --env-file .env.example config --format json |
    jq -er --arg app "ghcr.io/jasonbaron/channelvault@$digest" \
      '.services | select(.channelvault.image == $app) | .redis.image, .elasticsearch.image'
) > "$work/pinned-images"
diff -u "$work/pinned-images" "$work/kit-images"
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
