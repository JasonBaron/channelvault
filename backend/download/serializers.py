"""download serializers"""

# pylint: disable=abstract-method

from common.serializers import PaginationSerializer, ValidateUnknownFieldsMixin
from rest_framework import serializers
from video.src.constants import VideoTypeEnum


class DownloadItemSerializer(serializers.Serializer):
    """serialize download item"""

    auto_start = serializers.BooleanField(required=False)
    channel_id = serializers.CharField()
    channel_indexed = serializers.BooleanField()
    now_position = serializers.IntegerField(required=False)
    playlist_priority = serializers.BooleanField(required=False)
    channel_name = serializers.CharField()
    duration = serializers.CharField()
    message = serializers.CharField(required=False)
    blocked_reason = serializers.CharField(required=False)
    published = serializers.CharField(allow_null=True)
    status = serializers.ChoiceField(
        choices=["pending", "ignore"], required=False
    )
    timestamp = serializers.IntegerField(allow_null=True)
    title = serializers.CharField()
    vid_thumb_url = serializers.CharField(allow_null=True)
    vid_type = serializers.ChoiceField(choices=VideoTypeEnum.values())
    youtube_id = serializers.CharField()
    _index = serializers.CharField(required=False)
    _score = serializers.IntegerField(required=False)


class DownloadListSerializer(serializers.Serializer):
    """serialize download list"""

    window = serializers.DictField(required=False, allow_null=True)
    verification = serializers.DictField(required=False, allow_null=True)
    data = DownloadItemSerializer(many=True)
    scheduled = serializers.DictField(required=False)
    up_next = DownloadItemSerializer(many=True, required=False)
    paginate = PaginationSerializer()


class DownloadListQuerySerializer(
    ValidateUnknownFieldsMixin, serializers.Serializer
):
    """serialize query params for download list"""

    filter = serializers.ChoiceField(
        choices=["pending", "ignore"], required=False
    )
    vid_type = serializers.ChoiceField(
        choices=VideoTypeEnum.values_known(), required=False
    )
    channel = serializers.CharField(required=False, help_text="channel ID")
    page = serializers.IntegerField(required=False)
    q = serializers.CharField(required=False, help_text="Search Query")
    error = serializers.BooleanField(required=False, allow_null=True)


class DownloadListQueueDeleteQuerySerializer(serializers.Serializer):
    """serialize bulk delete download queue query string"""

    filter = serializers.ChoiceField(choices=["pending", "ignore"])
    channel = serializers.CharField(required=False, help_text="channel ID")
    vid_type = serializers.ChoiceField(
        choices=VideoTypeEnum.values_known(), required=False
    )


class AddDownloadItemSerializer(serializers.Serializer):
    """serialize single item to add"""

    youtube_id = serializers.CharField()
    status = serializers.ChoiceField(choices=["pending", "ignore-force"])


class AddToDownloadListSerializer(serializers.Serializer):
    """serialize add to download queue data"""

    data = AddDownloadItemSerializer(many=True)


class AddToDownloadQuerySerializer(serializers.Serializer):
    """add to queue query serializer"""

    autostart = serializers.BooleanField(required=False)
    flat = serializers.BooleanField(required=False)
    force = serializers.BooleanField(required=False)


class BulkUpdateDowloadQuerySerializer(serializers.Serializer):
    """serialize bulk update query"""

    filter = serializers.ChoiceField(choices=["pending", "ignore", "priority"])
    channel = serializers.CharField(required=False)
    vid_type = serializers.ChoiceField(
        choices=VideoTypeEnum.values_known(), required=False
    )
    error = serializers.BooleanField(required=False, allow_null=True)


class BulkUpdateDowloadDataSerializer(serializers.Serializer):
    """serialize data"""

    status = serializers.ChoiceField(
        choices=["pending", "ignore", "priority", "clear_error"]
    )


class UpNextEditSerializer(serializers.Serializer):
    """Move relative to another waiting video or drop manual priority."""

    action = serializers.ChoiceField(choices=["before", "after", "remove"])
    anchor = serializers.SlugField(required=False, max_length=128)

    def validate(self, attrs):
        is_move = attrs["action"] != "remove"
        if is_move != ("anchor" in attrs):
            raise serializers.ValidationError(
                "Only moves require a reference video."
            )
        return attrs


class DownloadQueueItemUpdateSerializer(serializers.Serializer):
    """update single download queue item"""

    status = serializers.ChoiceField(
        choices=["pending", "ignore", "ignore-force", "priority", "now"]
    )


class DownloadAggBucketSerializer(serializers.Serializer):
    """serialize bucket"""

    key = serializers.ListField(child=serializers.CharField())
    key_as_string = serializers.CharField()
    doc_count = serializers.IntegerField()


class DownloadAggsSerializer(serializers.Serializer):
    """serialize download channel bucket aggregations"""

    doc_count_error_upper_bound = serializers.IntegerField()
    sum_other_doc_count = serializers.IntegerField()
    buckets = DownloadAggBucketSerializer(many=True)


class WaitingGroupSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.RegexField(r"^[\w-]{11}$"),
        allow_empty=False,
        max_length=500,
    )
    action = serializers.ChoiceField(choices=["top", "bottom", "remove"])


class ScheduledOrderSerializer(WaitingGroupSerializer):
    action = serializers.ChoiceField(
        choices=["top", "up", "down", "bottom", "auto"]
    )
    revision = serializers.IntegerField(min_value=0)

    def validate(self, attrs):
        ids = attrs["ids"]
        if len(set(ids)) != len(ids) or (
            attrs["action"] in ("up", "down") and len(ids) != 1
        ):
            raise serializers.ValidationError("Check selected videos.")
        return attrs
