# Install ChannelVault

The alpha targets **new, private libraries on Linux AMD64**. After sign-in, [save one video](help/overview.md) or [look up a setting](help/README.md).

**Already have a library?** Use the [upgrade guide](upgrade.md). Both options here create a new installation. Keep your existing cache, Redis, Elasticsearch and media directories separate.

## Choose the right files

| Goal | Start here |
| --- | --- |
| New library with a local video folder | [Quick start](#quick-start) uses only the two files in `quickstart/`. |
| New library with password files and Docker volumes | [Release bundle](#install-with-password-files) uses the root `docker-compose.yml` and `deploy.sh`. |
| Separate media disk or NVIDIA GPU | Add [storage](../compose.storage.yaml) or [NVIDIA](../compose.nvidia.yaml) to the release bundle. These overlays extend the `tubearchivist` service. |
| Update a running stack, including Portainer | [Keep your existing Compose project](upgrade.md). The [Portainer check](../compose.portainer.yaml) only validates a local image. |

## Quick start

Use Docker Engine with Compose v2 on Linux AMD64. Choose a new directory with a unique name so Docker creates a separate project. When the installer archive contains a `quickstart/` folder, use the two files inside it for the exact app, patched Redis and Elasticsearch Wolfi images tested together. Keep the image settings as supplied.

The raw files on this branch use the stable app, upstream Redis 7 Alpine and pinned Elasticsearch Wolfi 9.5.9. For a new nightly test project, change both lines in `.env` before starting it.

```dotenv
CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault:nightly
CHANNELVAULT_REDIS_IMAGE=ghcr.io/jasonbaron/channelvault:redis-nightly
```

1. Use the two files from the bundle or download [compose.yaml](../quickstart/compose.yaml) and [.env.example](../quickstart/.env.example) using **Download raw file**. Save them together as `compose.yaml` and `.env`.
2. In `.env`, set `CV_PASSWORD` for the first admin login and `DATABASE_PASSWORD` for Elasticsearch. Generate a different random value for each with at least 24 letters and digits. Keep the file private. These values are visible to Docker administrators. For passwords stored in separate files, use the [release bundle](#install-with-password-files).
3. Create an empty `videos` directory writable by UID 1000 beside `compose.yaml` or set `VIDEO_FOLDER` to an existing empty directory writable by UID 1000 on the Docker host. Docker will refuse to start if the directory is missing. The app cache, Redis and Elasticsearch use separate Docker volumes.
4. In the installation directory, start the stack.

```bash
docker compose config --quiet && docker compose up -d
```

After a few minutes, open [localhost:8000](http://localhost:8000) on the Docker host. Sign in as `admin` with `CV_PASSWORD` and [save one video](getting-started.md). Changing the initial credentials in `.env` later does not reset an existing account.

### Using another computer

By default only the host can reach the web port. For private LAN access, set `BIND_IP` to the host’s LAN address and `CV_HOST` to the full URL you open, for example `http://192.168.1.50:8000`. If you change `HOST_PORT`, update the URL too. Set `TZ` before scheduling downloads. Keep Redis and Elasticsearch private and use HTTPS for remote access.

### If startup stalls

Run `docker compose ps -a` and `docker compose logs --tail 100 channelvault elasticsearch`. Check the video folder, available memory and the [Elasticsearch host setting](#1-prepare-the-host). A ready server returns HTTP 200 at [/api/ready/](http://localhost:8000/api/ready/). Redact private details before sharing logs. Never share `.env` or the output of `docker compose config`.

## Install with password files

For a **new library** on Linux AMD64 with Docker Engine, the Docker Compose v2 plugin, Bash, OpenSSL and GNU core utilities. Use a separate host or a unique Compose project with empty storage. Already have a library? Follow the [upgrade guide](upgrade.md).

### 1. Prepare the host

Check `docker compose version`, `docker compose ls -a` and `docker volume ls`. These examples use the project name `channelvault` by default. If that name or its volumes already exist, choose a different, unused directory name. Start in an empty working directory without exported Compose overrides.

Check `sysctl vm.max_map_count`. If it is below `1048576`, follow [Elastic’s host instructions](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod) to raise it on the Docker host and persist it. The example reserves a 1 GiB Java heap. Allow additional memory for Elasticsearch, workers, Redis and the OS.

### 2. Prepare a private install directory

Download **channelvault-install.tar.gz** and **SHA256SUMS** from the same [GitHub release](https://github.com/JasonBaron/channelvault/releases). The release bundle pins the application image by digest. Only use these commands when both assets are listed.

```bash
sha256sum -c SHA256SUMS &&
tar -xzf channelvault-install.tar.gz &&
bash channelvault-install/deploy.sh init "$HOME/channelvault"
```

#### Testing from a checkout

From a checkout, you can run `bash deploy.sh init "$HOME/channelvault"` from the repository root **instead**. This copies the sample configuration. It does not build your checkout. Set `CHANNELVAULT_IMAGE` to a matching published digest before starting. Check the matching source revision before using it. See [image choices](image-sources.md).

### 3. Choose where to store videos

```bash
cd "$HOME/channelvault" &&
vi .env
```

For a local test, keep the defaults. Set `TZ` to your time zone before scheduling. To connect from another machine on a trusted LAN, set both `CHANNELVAULT_BIND` to the server’s LAN address and `CV_HOST` to the browser URL, for example `192.168.1.50` and `http://192.168.1.50:8000`. For a different port, change `CHANNELVAULT_PORT` and the URL together. The default listener is local only. Keep the internal Redis and Elasticsearch services private.

Docker stores everything in named volumes by default. To save videos on a separate disk or array, first confirm the disk is mounted and choose an existing, empty, writable directory. Uncomment these two lines in `.env` before the first start.

```dotenv
COMPOSE_FILE=docker-compose.yml:compose.storage.yaml
CHANNELVAULT_MEDIA=/srv/media/channelvault
```

For an Unraid share the path might be `/mnt/user/channelvault-media`. Only `/youtube` moves. Cache, Redis and Elasticsearch stay on Docker volumes. A later mount change will not move existing files. For optional NVIDIA support see [media processing](media-processing.md#nvidia-trial-encoders).

### 4. Start and sign in

The initializer generates separate owner-only files in `secrets/`. On standard rootful Linux Docker, [Elasticsearch runs as UID 1000](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod). ChannelVault also runs as UID 1000 by default. Save the initial administrator password privately before changing ownership. Both files must be readable by UID 1000. For rootless Docker or remapped UIDs, use the mapped owner instead. Keep both files mode 0400.

```bash
cd "$HOME/channelvault" &&
if [ "$(id -u)" != 1000 ]; then sudo chown 1000:0 secrets/elastic_password secrets/admin_password; fi &&
docker compose config --quiet &&
docker compose up -d --wait --wait-timeout 300 &&
docker compose ps
```

Open [localhost:8000](http://localhost:8000) on the Docker host or use your configured address. Sign in with `CV_USERNAME` (default `admin`) and the contents of `secrets/admin_password`. Never attach either file to a bug report.

[Download and play one video](getting-started.md), then restart the app with `docker compose restart tubearchivist` and confirm the library is still there. If startup fails, check `docker compose ps -a` and the [troubleshooting steps](getting-started.md#troubleshooting). Do not rerun initialization on an existing stack.

## Existing settings and custom stacks

The supplied Compose files accept `CV_HOST` and `CV_USERNAME` or their original `TA_` names in `.env`. Quick start also accepts `TA_PASSWORD`. Compose uses the nonempty `CV_` value first and translates the supplied names for the app. The release bundle always reads the password from a file.

For **direct container settings** on builds with alias support, use either column. On images before `cv-60.1`, keep the original container names until you upgrade. You can switch one setting at a time.

| Preferred | Original | Purpose |
| --- | --- | --- |
| `CV_HOST` | `TA_HOST` | Browser URL including scheme and port |
| `CV_USERNAME`, `CV_PASSWORD` | `TA_USERNAME`, `TA_PASSWORD` | Initial administrator |
| `CV_PASSWORD_FILE` | `TA_PASSWORD_FILE` | Mounted admin password file |
| `CV_BIND_HOST`, `CV_PORT` | `TA_BIND_HOST`, `TA_PORT` | Listener inside the container |
| `CV_AUTO_UPDATE_YTDLP` | `TA_AUTO_UPDATE_YTDLP` | Optional startup update channel |
| `CV_MEDIA_DIR`, `CV_CACHE_DIR`, `CV_APP_DIR` | `TA_MEDIA_DIR`, `TA_CACHE_DIR`, `TA_APP_DIR` | Internal directories |
| `CV_LOGIN_AUTH_MODE`, `CV_LDAP`, `CV_LDAP_*` | `TA_LOGIN_AUTH_MODE`, `TA_LDAP`, `TA_LDAP_*` | Login and directory settings |
| `CV_ENABLE_AUTH_PROXY`, `CV_AUTH_PROXY_USERNAME_HEADER`, `CV_AUTH_PROXY_LOGOUT_URL` | `TA_ENABLE_AUTH_PROXY`, `TA_AUTH_PROXY_USERNAME_HEADER`, `TA_AUTH_PROXY_LOGOUT_URL` | Proxy authentication |

If you pass both names directly with different values, startup stops and identifies the conflicting settings. Choose either a password or its `_FILE` source, even when mixing prefixes. Leave service variables such as `REDIS_CON`, `ES_URL` and `ELASTIC_PASSWORD` unchanged. Keep existing service names, mounts and volumes when editing a Portainer stack. Use the full browser URL including `https://` behind a proxy. Bare hostnames allow same-origin requests only. Use a file secret for passwords containing dollar signs to avoid variable expansion.

LDAP deployments should leave `CV_LDAP_DISABLE_CERT_CHECK` unset. Only `1`, `true`, `yes` or `on` explicitly disable certificate checks. Older builds treated any nonempty string, including `false`, as an opt-out. If a private CA is in use, make sure the container trusts it before upgrading.

### Login and proxy access

ChannelVault allows 10 password attempts per username and source address each minute, up to 60 attempts per address across usernames. Successful logins count too. A limited request returns HTTP 429 with a `Retry-After` delay. The web workers share these counters in Redis. If Redis is unavailable, password login returns HTTP 503.

**Enable proxy authentication only when the proxy is the sole route to the app.** Anyone who can reach the app port directly can supply the trusted user header. Block direct access and have the proxy strip incoming identity headers, authenticate the user and set the header itself. Keep proxy authentication disabled for the standard install.

Watched badges are shared. Only admins can change a whole channel or playlist at once. Each viewer keeps a separate replay position. Leave automatic deletion off if another viewer's activity should never affect your archive.

## Configuration notes

- [Compose](../docker-compose.yml) uses [file-backed secrets](https://docs.docker.com/compose/how-tos/use-secrets/). The app reads `CV_PASSWORD_FILE` and shares `ELASTIC_PASSWORD_FILE` with [Elasticsearch](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-configure). The host files need their own protected backup.
- The sample uses `ES_URL=http://archivist-es:9200` and `REDIS_CON=redis://archivist-redis:6379`. Leave these internal names alone when using the sample.
- The app creates `/cache/.channelvault-signing-key` on first start. For a cache without hard links or Unix permissions use `CHANNELVAULT_SECRET_KEY_FILE` with a private mounted key of at least 50 random characters. Keep the same key for all workers. See [integration credentials](credentials.md) for the separate encryption key.
- Leave `CV_AUTO_UPDATE_YTDLP` (`TA_AUTO_UPDATE_YTDLP` on older images) unset to use the bundled version. Optional startup updates accept `release` or `nightly`.
