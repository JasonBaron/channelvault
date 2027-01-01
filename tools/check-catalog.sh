#!/usr/bin/env bash
# Run with the development Python environment active. Never use a live node.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
id=""
redis_id=""
cleanup() {
  if [[ -n "$redis_id" ]]; then docker stop "$redis_id" >/dev/null || true; fi
  if [[ -n "$id" ]]; then docker stop "$id" >/dev/null || true; fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
cluster="cv-test-$(openssl rand -hex 12)"
# Only mount disposable credentials, never the app cache.
mkdir "$tmp/tls"
openssl rand -hex 24 > "$tmp/password"
ELASTIC_PASSWORD=$(cat "$tmp/password")
export ELASTIC_PASSWORD
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext 'subjectAltName=IP:127.0.0.1' \
  -keyout "$tmp/tls/key.pem" -out "$tmp/tls/cert.pem" 2>"$tmp/tls.log" || {
    cat "$tmp/tls.log" >&2
    exit 1
  }
# The parent remains mode 0700. Let the unprivileged container read the key.
chmod 755 "$tmp/tls"
chmod 444 "$tmp/tls/"*.pem
id=$(docker run -d --rm -p 127.0.0.1::9200 \
  --tmpfs /usr/share/elasticsearch/data:uid=1000,gid=0,mode=0770 \
  --tmpfs /usr/share/elasticsearch/cv-snapshots:uid=1000,gid=0,mode=0770 \
  -v "$tmp/tls:/usr/share/elasticsearch/config/tls:ro" \
  -e "cluster.name=$cluster" -e discovery.type=single-node \
  -e ELASTIC_PASSWORD -e xpack.security.enabled=true \
  -e xpack.security.http.ssl.enabled=true \
  -e xpack.security.http.ssl.key=tls/key.pem \
  -e xpack.security.http.ssl.certificate=tls/cert.pem \
  -e path.repo=/usr/share/elasticsearch/cv-snapshots -e 'ES_JAVA_OPTS=-Xms512m -Xmx512m' \
  "$(cat tools/elasticsearch.image)")
addr=$(docker port "$id" 9200)
[[ "$addr" =~ ^127\.0\.0\.1:[0-9]+$ ]]
url="https://$addr"
# Give the recovery checks a private cache and broker, even on hosts
# already running ChannelVault. Do not inherit any host service addresses.
mkdir -p "$tmp/media" "$tmp/playlists" "$tmp/static/img"
cp frontend/public/img/default-playlist-thumb.jpg "$tmp/static/img/"
redis_password=$(openssl rand -hex 24)
docker build --pull --no-cache --load --iidfile "$tmp/redis-image" docker_assets/redis
redis_id=$(docker run -d --rm -p 127.0.0.1::6379 --tmpfs /data:uid=999,gid=999,mode=0700 --user redis \
  -e "DRILL_PASS=$redis_password" "$(cat "$tmp/redis-image")" \
  sh -ec 'exec redis-server --requirepass "$DRILL_PASS" --save ""')
redis_addr=$(docker port "$redis_id" 6379)
[[ "$redis_addr" =~ ^127\.0\.0\.1:[0-9]+$ ]]
printf 'redis://:%s@%s/0' "$redis_password" "$redis_addr" > "$tmp/redis-url"
runner=(python -B -u)
if [[ "${CV_CATALOG_COVERAGE:-0}" == 1 ]]; then
  runner+=(-m coverage run --append)
fi
env -i PATH="$PATH" HOME="$tmp" PYTHONPATH="$PWD/backend${PYTHONPATH:+:$PYTHONPATH}" \
  TA_APP_DIR="$tmp" TA_MEDIA_DIR="$tmp/media" REDIS_CON_FILE="$tmp/redis-url" \
  ES_SNAPSHOT_DIR=/usr/share/elasticsearch/cv-snapshots \
  TA_CACHE_DIR="$tmp" DJANGO_SETTINGS_MODULE=config.settings ES_URL="$url" \
  REQUESTS_CA_BUNDLE="$tmp/tls/cert.pem" ELASTIC_PASSWORD_FILE="$tmp/password" \
  CV_TEST_CLUSTER="$cluster" "${runner[@]}" tools/check_catalog.py
