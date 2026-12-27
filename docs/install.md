# Install ChannelVault

For a **new library** on Linux AMD64 with Docker Engine, the Docker Compose v2 plugin, Bash, OpenSSL and GNU core utilities. Use a separate host or a unique Compose project with empty storage. Already have a library? Follow the [upgrade guide](upgrade.md).

## 1. Prepare the host

Check `docker compose version`, `docker compose ls -a` and `docker volume ls`. These examples use the project name `channelvault` by default. If that name or its volumes already exist, choose a different, unused directory name. Start in an empty working directory without exported Compose overrides.

Check `sysctl vm.max_map_count`. If it is below `1048576`, follow [Elastic’s host instructions](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod) to raise it on the Docker host and persist it. The example reserves a 1 GiB Java heap. Allow additional memory for Elasticsearch, workers, Redis and the OS.

## 2. Prepare a private install directory

Download **channelvault-install.tar.gz** and **SHA256SUMS** from the same [GitHub release](https://github.com/JasonBaron/channelvault/releases). The release bundle pins the application image by digest. Only use these commands when both assets are listed.

```bash
sha256sum -c SHA256SUMS &&
tar -xzf channelvault-install.tar.gz &&
bash channelvault-install/deploy.sh init "$HOME/channelvault"
```

### Testing from a checkout

If there is no release yet, testers with this revision checked out can run `bash deploy.sh init "$HOME/channelvault"` from the repository root **instead**. This copies the sample configuration. It does not build your checkout. Set `CHANNELVAULT_IMAGE` to a matching published digest before starting. The moving `:main` image may predate support for password files. Check the matching source revision before using it. See [image choices](image-sources.md).

## 3. Choose where to store videos

```bash
cd "$HOME/channelvault" &&
vi .env
```

For a local test, keep the defaults. Set `TZ` to your time zone before scheduling. To connect from another machine on a trusted LAN, set both `CHANNELVAULT_BIND` to the server’s LAN address and `TA_HOST` to the browser URL, for example `192.168.1.50` and `http://192.168.1.50:8000`. For a different port, change `CHANNELVAULT_PORT` and the URL together. The default listener is local only. Keep the internal Redis and Elasticsearch services private.

Docker stores everything in named volumes by default. To save videos on a separate disk or array, first confirm the disk is mounted and choose an existing, empty, writable directory. Uncomment these two lines in `.env` before the first start.

```dotenv
COMPOSE_FILE=docker-compose.yml:compose.storage.yaml
CHANNELVAULT_MEDIA=/srv/media/channelvault
```

For an Unraid share the path might be `/mnt/user/channelvault-media`. Only `/youtube` moves. Cache, Redis and Elasticsearch stay on Docker volumes. A later mount change will not move existing files. For optional NVIDIA support see [media processing](media-processing.md#nvidia-trial-encoders).

## 4. Start and sign in

The initializer generates separate owner-only files in `secrets/`. On standard rootful Linux Docker, [Elasticsearch runs as UID 1000](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod). When the installer’s UID differs, give that UID access to the Elasticsearch file only. For rootless Docker or remapped UIDs, use the mapped owner instead. Keep both files mode 0400.

```bash
cd "$HOME/channelvault" &&
if [ "$(id -u)" != 1000 ]; then sudo chown 1000:0 secrets/elastic_password; fi &&
docker compose config --quiet &&
docker compose up -d --wait --wait-timeout 300 &&
docker compose ps
```

Open [localhost:8000](http://localhost:8000) on the Docker host or use your configured address. Sign in with `TA_USERNAME` (default `admin`) and the contents of `secrets/admin_password`. Read it privately and save it in your password manager. Never attach either file to a bug report.

[Download and play one video](getting-started.md), then restart the app with `docker compose restart tubearchivist` and confirm the library is still there. If startup fails, check `docker compose ps -a` and the [troubleshooting steps](getting-started.md#troubleshooting). Do not rerun initialization on an existing stack.

## Configuration notes

- [Compose](../docker-compose.yml) uses [file-backed secrets](https://docs.docker.com/compose/how-tos/use-secrets/). The app reads `TA_PASSWORD_FILE` and shares `ELASTIC_PASSWORD_FILE` with [Elasticsearch](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-configure). The host files need their own protected backup.
- The sample uses `ES_URL=http://archivist-es:9200` and `REDIS_CON=redis://archivist-redis:6379`. Leave these internal names alone when using the sample.
- The app creates `/cache/.channelvault-signing-key` on first start. For a cache without hard links or Unix permissions use `CHANNELVAULT_SECRET_KEY_FILE` with a private mounted key of at least 50 random characters. Keep the same key for all workers. See [integration credentials](credentials.md) for the separate encryption key.
- Leave `TA_AUTO_UPDATE_YTDLP` unset to use the bundled version. Optional startup updates accept `release` or `nightly`.
