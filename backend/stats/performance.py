"""Opt-in, instance-wide performance counters. No event or identity log."""

import time
from collections import Counter
from functools import lru_cache

from common.src.env_settings import EnvironmentSettings as Env
from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import extend_schema
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from stats.src.live import snapshot

PREFIX = Env.REDIS_NAME_SPACE + "performance:v1:"
FLAGS = PREFIX + "enabled"
LIVE = PREFIX + "live:"
# Count pulses without storing tab, user or video identifiers.
PULSE = """
if redis.call('HGET', KEYS[1], 'player') ~= '1' then return 0 end
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], 20)
return 1
"""
HOURS = (1, 6, 12, 24, 72, 168, 336, 720)
GROUPS = ("api", "browser", "player")
TIMINGS = {"api", "page_load", "first_byte", "startup"}
EVENTS = {
    "page_load": "browser",
    "first_byte": "browser",
    "script_error": "browser",
    "startup": "player",
    "waiting": "player",
    "media_error": "player",
    "overlap": "player",
}
FIELDS = set(EVENTS) | {"api", "server_error", "slow_api"}
FIELDS.update(name + "_ms" for name in TIMINGS)
UNAVAILABLE = (RedisError, ValueError, OSError)
# A disabled group cannot write, even from a tab with stale preferences.
INCREMENT = """
if redis.call('HGET', KEYS[1], ARGV[1]) ~= '1' then return 0 end
for i = 3, #ARGV, 2 do
    redis.call('HINCRBY', KEYS[2], ARGV[i], ARGV[i+1])
end
local hours = tonumber(redis.call('HGET', KEYS[1], 'hours')) or 24
redis.call('EXPIREAT', KEYS[2], ARGV[2] + hours * 3600)
return 1
"""


@lru_cache(maxsize=1)
def client():
    return Redis.from_url(
        Env.REDIS_CON,
        decode_responses=True,
        socket_timeout=0.1,
        socket_connect_timeout=0.1,
        retry=Retry(NoBackoff(), 0),
    )


def buckets(hours):
    hour = int(time.time()) // 3600
    return [PREFIX + str(hour - i) for i in range(hours)]


def retain(hours):
    # Recalculate expiry from the original UTC hour, never from edit time.
    pipe = client().pipeline()
    pipe.hset(FLAGS, "hours", hours)
    for key in buckets(max(HOURS)):
        start = int(key.removeprefix(PREFIX))
        pipe.expireat(key, (start + hours) * 3600)
    pipe.execute()


def pulse_keys():
    slot = int(time.time()) // 10
    return (LIVE + str(slot), LIVE + str(slot - 1))


def record_pulse():
    try:
        client().eval(PULSE, 2, FLAGS, pulse_keys()[0])
    except UNAVAILABLE:
        return unavailable()
    return Response(status=204)


def configure(data):
    if not isinstance(data, dict):
        return False
    if data.keys() == {"hours"}:
        hours = data["hours"]
        if type(hours) is not int or hours not in HOURS:
            return False
        retain(hours)
        return True
    if (
        data.keys() == {"group", "enabled"}
        and data["group"] in GROUPS
        and isinstance(data["enabled"], bool)
    ):
        if data == {"group": "player", "enabled": False}:
            pipe = client().pipeline()
            pipe.hset(FLAGS, "player", 0)
            pipe.delete(*pulse_keys())
            pipe.execute()
        else:
            client().hset(FLAGS, data["group"], int(data["enabled"]))
        return True
    return False


def count(group, values):
    hour = int(time.time()) // 3600
    pairs = [item for pair in values.items() for item in pair]
    client().eval(
        INCREMENT,
        2,
        FLAGS,
        PREFIX + str(hour),
        group,
        hour * 3600,
        *pairs,
    )


def record_api(status, elapsed):
    """Never fail an application request if telemetry storage is down."""
    values = {"api": 1, "api_ms": round(elapsed * 1000)}
    if status >= 500:
        values["server_error"] = 1
    if elapsed >= 1:
        values["slow_api"] = 1
    try:
        count("api", values)
    except UNAVAILABLE:
        return


def flags():
    data = client().hgetall(FLAGS)
    return {key: data.get(key) == "1" for key in GROUPS}


def summary(hours):
    totals = Counter()
    pipe = client().pipeline(transaction=False)
    for key in buckets(hours):
        pipe.hgetall(key)
    for row in pipe.execute():
        totals.update({k: int(v) for k, v in row.items() if k in FIELDS})
    return {k: totals[k] for k in sorted(FIELDS)}


def reply(data):
    return Response(data, headers={"Cache-Control": "private, no-store"})


def unavailable():
    return Response({"error": "Metrics unavailable."}, status=503)


class LiveView(ApiBaseView):
    """Compute deltas in the admin browser. No server metrics history."""

    permission_classes = [IsAuthenticated, AdminOnly]

    @extend_schema(responses={200: dict})
    def get(self, request):
        try:
            pipe = client().pipeline()
            pipe.hget(FLAGS, "player")
            pipe.get(pulse_keys()[1])
            enabled, pulses = pipe.execute()
            playing = int(pulses or 0) if enabled == "1" else None
        except UNAVAILABLE:
            return unavailable()
        return reply({**snapshot(), "playing": playing})


class PerformanceView(ApiBaseView):
    """Only administrators can read, enable or clear diagnostics."""

    permission_classes = [IsAuthenticated, AdminOnly]
    parser_classes = [JSONParser]

    @extend_schema(responses={200: dict})
    def get(self, request):
        try:
            hours = int(client().hget(FLAGS, "hours") or 24)
            if hours not in HOURS:
                return unavailable()
            return reply(
                {"enabled": flags(), "hours": hours, "totals": summary(hours)}
            )
        except UNAVAILABLE:
            return unavailable()

    @extend_schema(request=dict, responses={200: dict})
    def patch(self, request):
        try:
            if not configure(request.data):
                return Response(status=400)
        except UNAVAILABLE:
            return unavailable()
        return self.get(request)

    @extend_schema(responses={200: dict})
    def delete(self, request):
        try:
            client().delete(*buckets(max(HOURS)), *pulse_keys())
        except UNAVAILABLE:
            return unavailable()
        return self.get(request)


class SampleView(ApiBaseView):
    """Accept only a fixed event type and bounded integer duration."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: dict})
    def get(self, request):
        try:
            state = flags()
            return reply({k: state[k] for k in ("browser", "player")})
        except UNAVAILABLE:
            return unavailable()

    @extend_schema(request=dict, responses={204: None})
    def post(self, request):
        length = request.META.get("CONTENT_LENGTH") or ""
        if not length.isdecimal() or len(length) > 3 or int(length) > 128:
            return Response(status=413)
        data = request.data
        if not isinstance(data, dict):
            return Response(status=400)
        if data == {"event": "playing"}:
            return record_pulse()
        event = data.get("event")
        if not isinstance(event, str) or event not in EVENTS:
            return Response(status=400)
        fields = {"event", "ms"} if event in TIMINGS else {"event"}
        if data.keys() != fields:
            return Response(status=400)
        values = {event: 1}
        if event in TIMINGS:
            ms = data["ms"]
            if type(ms) is not int or not 0 <= ms <= 300000:
                return Response(status=400)
            values[event + "_ms"] = ms
        try:
            count(EVENTS[event], values)
        except UNAVAILABLE:
            return unavailable()
        return Response(status=204)
