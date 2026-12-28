#!/usr/bin/env bash
# Run with the development Python environment active. Never use a live node.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
cluster="cv-test-$(openssl rand -hex 12)"
id=$(docker run -d --rm -p 127.0.0.1::9200 \
  --tmpfs /usr/share/elasticsearch/data:uid=1000,gid=0,mode=0770 \
  --tmpfs /tmp/cv-snapshots:uid=1000,gid=0,mode=0770 \
  -e "cluster.name=$cluster" -e discovery.type=single-node \
  -e xpack.security.enabled=false -e path.repo=/tmp/cv-snapshots \
  -e 'ES_JAVA_OPTS=-Xms512m -Xmx512m' \
  docker.elastic.co/elasticsearch/elasticsearch:9.5.5)
trap 'docker stop "$id" >/dev/null; rm -rf -- "$tmp"' EXIT
addr=$(docker port "$id" 9200)
[[ "$addr" =~ ^127\.0\.0\.1:[0-9]+$ ]]
for _ in {1..90}; do
  if curl -fs "http://$addr" >/dev/null; then break; fi
  sleep 1
done
runner=(python -B -u)
if [[ "${CV_CATALOG_COVERAGE:-0}" == 1 ]]; then
  runner+=(-m coverage run --append)
fi
env -i PATH="$PATH" HOME="$tmp" PYTHONPATH="$PWD/backend${PYTHONPATH:+:$PYTHONPATH}" TA_CACHE_DIR="$tmp" \
  DJANGO_SETTINGS_MODULE=config.settings ES_URL="http://$addr" \
  CV_TEST_CLUSTER="$cluster" "${runner[@]}" tools/check_catalog.py
