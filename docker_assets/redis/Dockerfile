# Preserve the upstream entrypoint, redis user, /data and Redis 7 RDB format.
FROM redis:7.4.12-alpine3.22@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe

# Refresh only the BusyBox and OpenSSL families from signed Alpine repositories.
RUN apk --no-cache upgrade busybox busybox-binsh ssl_client libcrypto3 libssl3 \
    && redis-server --version | grep -F 'v=7.4.12 '
