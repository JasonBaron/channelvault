"""appsettings erializers"""

# pylint: disable=abstract-method

from decimal import Decimal

from common.serializers import ValidateUnknownFieldsMixin
from rest_framework import serializers


class BackupFileSerializer(serializers.Serializer):
    """serialize backup file"""

    filename = serializers.CharField()
    file_path = serializers.CharField()
    file_size = serializers.IntegerField()
    timestamp = serializers.CharField()
    reason = serializers.CharField()


class AppConfigSubSerializer(
    ValidateUnknownFieldsMixin, serializers.Serializer
):
    """serialize app config subscriptions"""

    channel_size = serializers.IntegerField(required=False, allow_null=True)
    live_channel_size = serializers.IntegerField(
        required=False, allow_null=True
    )
    shorts_channel_size = serializers.IntegerField(
        required=False, allow_null=True
    )
    playlist_size = serializers.IntegerField(required=False, allow_null=True)
    playlist_refresh_hours = serializers.IntegerField(
        required=False, allow_null=True, min_value=0, max_value=720
    )
    channel_playlist_refresh_hours = serializers.IntegerField(
        required=False, allow_null=True, min_value=0, max_value=720
    )
    auto_start = serializers.BooleanField(required=False)
    extract_flat = serializers.BooleanField(required=False)


class AppConfigDownloadsSerializer(
    ValidateUnknownFieldsMixin, serializers.Serializer
):
    """serialize app config downloads config"""

    limit_speed = serializers.IntegerField(allow_null=True)
    limit_percent = serializers.FloatField(
        min_value=0.01, max_value=100, allow_null=True, required=False
    )
    limit_reference_mbps = serializers.FloatField(
        min_value=0.001, max_value=1_000_000, allow_null=True, required=False
    )
    sleep_interval = serializers.IntegerField(allow_null=True)
    autodelete_days = serializers.IntegerField(allow_null=True, min_value=0)
    format = serializers.CharField(allow_null=True)
    format_sort = serializers.CharField(allow_null=True)
    add_metadata = serializers.BooleanField()
    subtitle = serializers.CharField(allow_null=True)
    subtitle_source = serializers.ChoiceField(
        choices=["auto", "user"], allow_null=True
    )
    subtitle_index = serializers.BooleanField()
    comment_max = serializers.CharField(allow_null=True)
    comment_sort = serializers.ChoiceField(
        choices=["top", "new"], allow_null=True
    )
    cookie_import = serializers.BooleanField()
    pot_provider_url = serializers.CharField(allow_null=True)
    throttledratelimit = serializers.IntegerField(allow_null=True)
    extractor_lang = serializers.CharField(allow_null=True)
    integrate_ryd = serializers.BooleanField()
    integrate_sponsorblock = serializers.BooleanField()

    def validate(self, attrs):
        """Keep the effective KiB/s limit consistent with a saved share."""
        current = self.context.get("downloads", {})
        threshold = attrs.get(
            "throttledratelimit", current.get("throttledratelimit")
        )
        percent = attrs.get("limit_percent")
        reference = attrs.get("limit_reference_mbps")
        if percent is None and reference is None:
            if "limit_speed" in attrs:
                # Fixed limits from older clients also leave percentage mode.
                attrs.update(limit_percent=None, limit_reference_mbps=None)
            elif "limit_percent" in attrs or "limit_reference_mbps" in attrs:
                raise serializers.ValidationError(
                    "Provide a fixed limit or both percentage and speed."
                )
            elif (
                "throttledratelimit" in attrs
                and current.get("limit_percent")
                and threshold
                and threshold >= current["limit_speed"]
            ):
                raise serializers.ValidationError(
                    "Keep the retry threshold below the limit."
                )
            return attrs
        if percent is None or reference is None:
            raise serializers.ValidationError(
                "Send both percentage and speed."
            )

        share = Decimal(str(percent))
        speed = Decimal(str(reference))
        if (
            not share.is_finite()
            or not speed.is_finite()
            or share.as_tuple().exponent < -2
            or speed.as_tuple().exponent < -3
        ):
            raise serializers.ValidationError("Invalid percentage or speed.")
        cap = int(speed * 10000 * share / 8192)
        if cap <= (threshold or 0) or cap < 1:
            raise serializers.ValidationError("Limit too low for retries.")
        attrs["limit_speed"] = cap
        return attrs


class AppConfigAppSerializer(
    ValidateUnknownFieldsMixin, serializers.Serializer
):
    """serialize app config"""

    enable_snapshot = serializers.BooleanField()
    enable_cast = serializers.BooleanField()
    update_channel = serializers.ChoiceField(
        choices=("auto", "main", "develop", "off"), required=False
    )


class AppConfigSerializer(ValidateUnknownFieldsMixin, serializers.Serializer):
    """serialize appconfig"""

    subscriptions = AppConfigSubSerializer(required=False)
    downloads = AppConfigDownloadsSerializer(required=False)
    application = AppConfigAppSerializer(required=False)


class CookieValidationSerializer(serializers.Serializer):
    """serialize cookie validation response"""

    cookie_enabled = serializers.BooleanField()
    locked = serializers.BooleanField()
    status = serializers.BooleanField(required=False)
    validated = serializers.IntegerField(required=False)
    validated_str = serializers.CharField(required=False)


class CookieUpdateSerializer(serializers.Serializer):
    """serialize cookie to update"""

    cookie = serializers.CharField()


class RescanFileSystemConfig(serializers.Serializer):
    """serialize rescan filesystem config"""

    ignore_error = serializers.BooleanField()
    prefer_local = serializers.BooleanField()


class ManualImportConfig(serializers.Serializer):
    """serialize for manual import task"""

    ignore_error = serializers.BooleanField()
    prefer_local = serializers.BooleanField()


class SnapshotItemSerializer(serializers.Serializer):
    """serialize snapshot response"""

    id = serializers.CharField()
    state = serializers.CharField()
    es_version = serializers.CharField()
    start_date = serializers.CharField()
    end_date = serializers.CharField()
    end_stamp = serializers.IntegerField()
    duration_s = serializers.IntegerField()


class SnapshotListSerializer(serializers.Serializer):
    """serialize snapshot list response"""

    next_exec = serializers.IntegerField()
    next_exec_str = serializers.CharField()
    expire_after = serializers.CharField()
    snapshots = SnapshotItemSerializer(many=True)


class SnapshotCreateResponseSerializer(serializers.Serializer):
    """serialize new snapshot creating response"""

    snapshot_name = serializers.CharField()


class SnapshotRestoreResponseSerializer(serializers.Serializer):
    """serialize snapshot restore response"""

    accepted = serializers.BooleanField()


class TokenResponseSerializer(serializers.Serializer):
    """serialize token response"""

    token = serializers.CharField(allow_null=True)


class SpeedTestSerializer(serializers.Serializer):
    """Server-side download sample excluding warmup."""

    mbps = serializers.FloatField()
    samples_mbps = serializers.ListField(child=serializers.FloatField())
    bytes_measured = serializers.IntegerField()
    seconds = serializers.FloatField()
