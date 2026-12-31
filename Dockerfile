# multi stage to build tube archivist
# build python wheel, download and extract ffmpeg, copy into final image

FROM node:24.22.1-alpine AS npm-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --include=optional

FROM node:24.22.1-alpine AS node-builder

# RUN npm config set registry https://registry.npmjs.org/

COPY --from=npm-builder /frontend/node_modules /frontend/node_modules
COPY ./frontend /frontend
WORKDIR /frontend

RUN node --test tests/downloadOptions.test.mjs && npm run lint
ARG CHANNELVAULT_BUILD=local
RUN VITE_CHANNELVAULT_BUILD="$CHANNELVAULT_BUILD" npm run build

WORKDIR /

# Update pip's bundled trust store for all Python stages
FROM python:3.14.11-slim-trixie AS python-base

RUN python -m pip install --only-binary :all: --no-cache-dir pip==26.3.1

# First stage to build python wheel
FROM python-base AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libldap2-dev \
        libsasl2-dev \
        libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# install requirements
COPY requirements/runtime.lock /runtime.lock
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN python -m venv "$VIRTUAL_ENV" \
    && python -m pip install --only-binary :all: --no-cache-dir pip==26.3.1 \
    && for wait in 0 10 30; do \
        sleep "$wait"; \
        python -m pip install --only-binary :all: --no-binary=python-ldap --require-hashes --no-cache-dir -r /runtime.lock && exit 0; \
    done; exit 1

# build ffmpeg
FROM python-base AS ffmpeg-builder

ARG TARGETPLATFORM

COPY docker_assets/ffmpeg_download.py ffmpeg_download.py
RUN python ffmpeg_download.py $TARGETPLATFORM

# Dedicated HEVC trial encoder. Other features retain the full FFmpeg build.
FROM python-base AS nvenc-builder
ARG TARGETARCH
COPY docker_assets/build_nvenc.sh /tmp/build_nvenc.sh
RUN mkdir /out && if [ "$TARGETARCH" = amd64 ]; then \
    apt-get update && apt-get install -y --no-install-recommends \
      build-essential pkg-config nasm curl xz-utils ca-certificates \
    && sh /tmp/build_nvenc.sh /out/ffmpeg-cv-nvenc; fi

# build final image
FROM python-base AS tubearchivist
ARG CHANNELVAULT_BUILD=local
ARG CHANNELVAULT_CHANNEL=main
ENV CHANNELVAULT_BUILD=$CHANNELVAULT_BUILD CHANNELVAULT_CHANNEL=$CHANNELVAULT_CHANNEL

ENV PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    HOME=/tmp

COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

# copy build requirements
COPY --from=builder /opt/venv /opt/venv

# copy ffmpeg
COPY --from=nvenc-builder /out/ /usr/local/bin/
COPY --from=ffmpeg-builder \
    ./ffmpeg/ffmpeg \
    ./ffprobe/ffprobe \
    /usr/bin/

# Apply runtime security updates before installing the remaining tools.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
        atomicparsley \
        tini \
        curl \
    && mkdir -p /cache /youtube \
    && rm -rf /var/lib/apt/lists/*

# Allow Celery to resolve the default Compose group without changing
# the runtime user, mounted file ownership or container privileges.
RUN getent group 999 >/dev/null || groupadd --system --gid 999 channelvault

# copy application into container
COPY ./backend /app
COPY --chmod=755 \
    ./docker_assets/run.sh \
    ./docker_assets/backend_start.py \
    ./docker_assets/supervisor.py \
    /app/

COPY --from=node-builder ./frontend/dist /app/static

# Use a throwaway signing key for static assets. Keep runtime keys out of layers.
RUN CHANNELVAULT_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
    python /app/manage.py collectstatic --noinput -c

# New Docker volumes inherit ownership from these empty mount points.
# Existing mounts are never rewritten by the entrypoint.
RUN groupadd --gid 1000 cvapp \
    && useradd --no-create-home --uid 1000 --gid 1000 --shell /usr/sbin/nologin cvapp \
    && chown 1000:1000 /cache /youtube
USER 1000:1000
VOLUME ["/cache", "/youtube"]

# start
WORKDIR /app
EXPOSE 8000

ENTRYPOINT ["/bin/tini", "--"]
CMD ["./run.sh"]
