#!/usr/bin/env bash
# Run a freshly packaged kit on a disposable Docker host. Never use existing data.
set -euo pipefail
umask 077
if [[ $# != 3 || ! $2 =~ ^sha256:[0-9a-f]{64}$ || ! $3 =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash tools/check-clean-install.sh KIT_DIRECTORY DIGEST REVISION" >&2
  exit 2
fi
kit=$(cd "$1" && pwd)
service=tubearchivist
cache=archivist-redis
catalog=archivist-es
if [[ ${CV_TEST_QUICKSTART:-0} == 1 ]]; then
  service=channelvault
  cache=redis
  catalog=elasticsearch
fi
image="ghcr.io/jasonbaron/channelvault@$2"
revision=$3
[[ "${REDIS_DIGEST:-}" =~ ^sha256:[a-f0-9]{64}$ ]]
expected_redis="ghcr.io/jasonbaron/channelvault@$REDIS_DIGEST"
expected_es=$(cat "$(dirname "$0")/elasticsearch.image")
work=$(mktemp -d)
unset CV_PASSWORD TA_PASSWORD DATABASE_PASSWORD HOST_PORT VIDEO_FOLDER BIND_IP
unset COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_PROFILES CHANNELVAULT_IMAGE CHANNELVAULT_MEDIA
unset CHANNELVAULT_REDIS_IMAGE CHANNELVAULT_PULL_POLICY CHANNELVAULT_BIND CHANNELVAULT_PORT TA_HOST TA_USERNAME CV_HOST CV_USERNAME
export COMPOSE_PROJECT_NAME
COMPOSE_PROJECT_NAME="cvclean$(openssl rand -hex 8)"
started=false
cleanup() {
  if [[ $started == true ]]; then
    docker compose down --volumes --timeout 75 || return 1
  fi
  if [[ $service == channelvault && $(uname) == Linux && $(id -u) != 1000 && -d $work/videos ]]; then
    sudo -n chown -R "$(id -u)" "$work/videos"
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT
cd "$work"
cp "$kit"/{channelvault-install.tar.gz,SHA256SUMS} .
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
tar -xzf channelvault-install.tar.gz
if [[ $service == channelvault ]]; then
  kit="$work/channelvault-install/quickstart"
  cp "$kit/compose.yaml" .
  sed -e "s/^CV_PASSWORD=.*/CV_PASSWORD=$(openssl rand -hex 24)/" \
      -e "s/^DATABASE_PASSWORD=.*/DATABASE_PASSWORD=$(openssl rand -hex 24)/" \
      "$kit/.env.example" > .env
  mkdir videos
  if [[ $(uname) == Linux && $(id -u) != 1000 ]]; then
    sudo -n chown 1000:0 videos
  fi
  docker compose config --format json | jq -e --arg image "$image" --arg dir "$work/videos" '
    .services.channelvault.image == $image and
    .services.channelvault.ports[0].host_ip == "127.0.0.1" and
    .services.channelvault.ports[0].published == "8000" and
    any(.services.channelvault.volumes[]; .type == "bind" and .source == $dir and .target == "/youtube") and
    all(.volumes[]; .external != true)' >/dev/null
else
  bash channelvault-install/deploy.sh init trial
  cd trial
  docker compose config --format json | jq -e --arg image "$image" '
    .services.tubearchivist.image == $image and
    .services.tubearchivist.ports[0].host_ip == "127.0.0.1" and
    .services.tubearchivist.ports[0].published == "8000" and
    (all(.services[].volumes[]; .type == "volume")) and
    (all(.volumes[]; .external != true))' >/dev/null
  if [[ $(uname) == Linux && $(id -u) != 1000 ]]; then
    sudo -n chown 1000:0 secrets/elastic_password secrets/admin_password
  fi
fi

app() { docker compose exec -T "$service" "$@"; }
verify_install() {
  local container
  container=$(docker compose ps -q "$service")
  [[ "$(docker inspect --format '{{.Config.Image}}' "$container")" == "$image" ]]
  [[ "$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container")" == "$revision" ]]
  curl -4fsS --max-time 10 --retry 12 --retry-connrefused --retry-delay 5 \
    http://localhost:8000/api/ready/ | jq -e 'length > 0 and all(.[]; . == true)' >/dev/null
  [[ $(app id -u) == 1000 ]]
  app python manage.py migrate --check
  app python - <<'PY'
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
import json
import os

client = HTTPConnection("localhost", 8000, timeout=10)
media = "/media/stream/UC" + "a" * 22 + "/" + "b" * 11 + ".mp4"
headers = {"Range": "bytes=2-5"}

def request(method, path, status, body=None):
    client.request(method, path, body, headers)
    response = client.getresponse()
    data = response.read()
    if response.status != status:
        raise SystemExit(f"{method} {path} returned {response.status}, expected {status}")
    return response, data

request("GET", media, 403)
password = os.environ.get("CV_PASSWORD") or Path("/run/secrets/admin_password").read_text().strip()
headers = {"Content-Type": "application/json"}
login, _ = request("POST", "/api/user/login/", 204,
                   json.dumps({"username": "admin", "password": password}))
cookies = SimpleCookie()
for name, value in login.getheaders():
    if name.lower() == "set-cookie":
        cookies.load(value)
headers = {"Cookie": cookies.output(header="", attrs=[], sep="; ").strip()}
_, data = request("GET", "/api/user/account/", 200)
if json.loads(data).get("is_superuser") is not True:
    raise SystemExit("Expected the generated administrator account")
headers["Range"] = "bytes=2-5"
response, data = request("GET", media, 206)
if data != b"2345" or response.getheader("Content-Range") != "bytes 2-5/10":
    raise SystemExit("Unexpected media range")
PY
}

docker compose config --format json |
  jq -e --arg cache "$cache" --arg catalog "$catalog" --arg redis "$expected_redis" --arg es "$expected_es" \
    '.services[$cache].image == $redis and .services[$catalog].image == $es' >/dev/null
started=true
docker compose up -d --wait --wait-timeout 300
app python - <<'PY'
from pathlib import Path
folder = Path("/youtube") / ("UC" + "a" * 22)
folder.mkdir()
(folder / ("b" * 11 + ".mp4")).write_bytes(b"0123456789")
PY
verify_install
app python manage.py protect_credentials --init-key
app sha256sum /cache/.channelvault-signing-key /cache/.channelvault-credentials/key > "$work/key-checks"
# Require Redis to persist a queue across a real container replacement.
redis_cli() { docker compose exec -T "$cache" redis-cli --raw "$@"; }
docker compose stop "$service"
[[ $(redis_cli RPUSH cv:installer:queue consumed first second) == 3 ]]
[[ $(redis_cli LPOP cv:installer:queue) == consumed ]]
[[ $(redis_cli SAVE) == OK ]]
docker compose up -d --force-recreate --wait --wait-timeout 300
[[ $(redis_cli LRANGE cv:installer:queue 0 -1) == $'first\nsecond' ]]
app sha256sum --check --status < "$work/key-checks"
verify_install
app python manage.py protect_credentials
# Capture only the immutable image IDs used by this disposable installation.
if [[ -n ${CV_SCAN_DIR:-} ]]; then
  if [[ $service == tubearchivist ]]; then mkdir -m 700 "$CV_SCAN_DIR"; fi
  for db in "$cache" "$catalog"; do
    file="$CV_SCAN_DIR/archivist-es.id"
    if [[ $db == "$cache" ]]; then file="$CV_SCAN_DIR/archivist-redis.id"; fi
    id=$(docker inspect --format '{{.Image}}' "$(docker compose ps -q "$db")")
    if [[ $service == tubearchivist ]]; then
      echo "$id" > "$file"
    else
      test "$id" = "$(cat "$file")"
    fi
  done
fi
echo "Clean install and recreation passed for $image at $revision"
