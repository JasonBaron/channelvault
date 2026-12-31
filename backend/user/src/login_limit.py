"""Reserve login attempts across all web workers before password checks."""

from common.src.ta_redis import RedisArchivist
from django.utils.crypto import salted_hmac

WINDOW = 60
ACCOUNT_LIMIT = 10
SOURCE_LIMIT = 60


def reserve(request, username):
    """Return seconds until retry, or zero when this attempt may proceed."""
    # Use the socket peer. Client-supplied forwarding headers are untrusted.
    peer = request.META.get("REMOTE_ADDR") or "unknown"
    cache = RedisArchivist()
    prefix = cache.NAME_SPACE + "login:"
    with cache.conn.pipeline() as pipe:
        for label in (peer, peer + ":" + username.casefold()):
            key = (
                prefix
                + salted_hmac("login", label, algorithm="sha256").hexdigest()
            )
            pipe.incr(key)
            # Never extend a window, even on a rejected request.
            pipe.expire(key, WINDOW, nx=True)
            pipe.ttl(key)
        total, _, total_ttl, attempts, _, account_ttl = pipe.execute()

    return max(
        max(1, total_ttl) if total > SOURCE_LIMIT else 0,
        max(1, account_ttl) if attempts > ACCOUNT_LIMIT else 0,
    )
