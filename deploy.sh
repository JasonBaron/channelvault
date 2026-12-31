#!/usr/bin/env bash
# Prepare a fresh installation locally. This never starts or updates services.
set -euo pipefail
umask 077

if [[ $# != 2 || $1 != init || -z $2 ]]; then
  echo "Usage: bash deploy.sh init <new-directory>" >&2
  echo "For existing installations see docs/upgrade.md." >&2
  exit 2
fi

source_dir=$(cd "$(dirname "$0")" && pwd)
target=$2
command -v openssl >/dev/null || { echo "Install OpenSSL first." >&2; exit 1; }
docker compose version >/dev/null
mkdir -m 700 -- "$target" || { echo "Choose a new directory. Existing installs are never overwritten." >&2; exit 1; }
cp "$source_dir"/{docker-compose.yml,compose.storage.yaml,compose.nvidia.yaml} "$target/"
cp "$source_dir/.env.example" "$target/.env"
cd -- "$target"
mkdir -m 700 secrets
openssl rand -hex 24 > secrets/admin_password
openssl rand -hex 32 > secrets/elastic_password
chmod 400 secrets/admin_password secrets/elastic_password
docker compose config --quiet
echo "Prepared $PWD. Review .env before starting Docker Compose."
if [[ $(id -u) != 1000 ]]; then
  echo "For standard Linux Docker, run in the new directory before starting:"
  echo "sudo chown 1000:0 secrets/elastic_password secrets/admin_password"
fi
echo "Sign in with CV_USERNAME (formerly TA_USERNAME) and the password in secrets/admin_password."
