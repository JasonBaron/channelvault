"""playlist serializers"""

# pylint: disable=abstract-method

from common.serializers import PaginationSerializer
from rest_framework import serializers


class PlaylistEntrySerializer(serializers.Serializer):
    """serialize single playlist entry"""

    youtube_id = serializers.CharField()
    title = serializers.CharField()
    uploader = serializers.CharField(allow_null=True)
    idx = serializers.IntegerField()
    downloaded = serializers.BooleanField()
    availability = serializers.CharField(required=False)
    watched = serializers.BooleanField(required=False)


class ResumeSerializer(serializers.Serializer):
    """The client reconciles this bookmark with current saved entries."""

    video = serializers.RegexField(r"^[A-Za-z0-9_-]{11}$")
    seconds = serializers.IntegerField(min_value=0, max_value=2147483647)
    audio = serializers.BooleanField()
    position = serializers.IntegerField(min_value=0, max_value=2147483647)
    following = serializers.RegexField(r"^[A-Za-z0-9_-]{11}$", required=False)
    shuffled = serializers.BooleanField(default=False)
    order = serializers.ListField(
        child=serializers.RegexField(r"^[A-Za-z0-9_-]{11}$"),
        required=False,
        max_length=10000,
    )

    def validate(self, attrs):
        order = attrs.get("order")
        if order is not None:
            index = attrs["position"]
            if index >= len(order) or order[index] != attrs["video"]:
                raise serializers.ValidationError("Invalid playback order.")
        return attrs


class PlaylistSerializer(serializers.Serializer):
    """serialize playlist"""

    playlist_active = serializers.BooleanField()
    playlist_channel = serializers.CharField()
    playlist_channel_id = serializers.CharField()
    playlist_description = serializers.CharField(
        allow_null=True, required=False
    )
    playlist_entries = PlaylistEntrySerializer(many=True)
    resume = ResumeSerializer(required=False, read_only=True)
    playlist_counts = serializers.DictField(
        child=serializers.IntegerField(), required=False
    )
    playlist_id = serializers.CharField()
    playlist_last_refresh = serializers.CharField()
    playlist_published = serializers.DateField(required=False)
    playlist_updated = serializers.DateField(required=False)
    first_saved_upload = serializers.DateField(required=False)
    last_saved_upload = serializers.DateField(required=False)
    playlist_name = serializers.CharField()
    playlist_subscribed = serializers.BooleanField()
    playlist_sort_order = serializers.ChoiceField(choices=["top", "bottom"])
    playlist_thumbnail = serializers.CharField()
    playlist_type = serializers.ChoiceField(choices=["regular", "custom"])
    _index = serializers.CharField(required=False)
    _score = serializers.IntegerField(required=False)


class HiddenRuleSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["channel", "playlist"])
    target = serializers.CharField()
    label = serializers.CharField()


class PlaylistListSerializer(serializers.Serializer):
    """serialize list of playlists"""

    data = PlaylistSerializer(many=True)
    hidden_rules = HiddenRuleSerializer(many=True, required=False)
    paginate = PaginationSerializer()


class PlaylistListQuerySerializer(serializers.Serializer):
    """serialize playlist list query params"""

    channel = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        help_text="Repeat channel for playlists from any selected channel.",
    )
    visibility = serializers.ChoiceField(
        choices=["visible", "all"], required=False
    )
    counts = serializers.BooleanField(required=False, default=False)
    subscribed = serializers.BooleanField(required=False, allow_null=True)
    type = serializers.ChoiceField(
        choices=["regular", "custom"], required=False
    )
    page = serializers.IntegerField(required=False)


class PlaylistChannelQuerySerializer(serializers.Serializer):
    """Cursor for the playlist channel picker."""

    after = serializers.CharField(required=False)


class PlaylistChannelSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()


class PlaylistChannelsSerializer(serializers.Serializer):
    channels = PlaylistChannelSerializer(many=True)
    after = serializers.CharField(allow_null=True)


class PlaylistSingleAddSerializer(serializers.Serializer):
    """single item to add"""

    playlist_id = serializers.CharField()
    playlist_subscribed = serializers.ChoiceField(choices=[True])


class PlaylistBulkAddSerializer(serializers.Serializer):
    """bulk add playlists serializers"""

    data = PlaylistSingleAddSerializer(many=True)


class PlaylistSingleUpdate(serializers.Serializer):
    """update state of single playlist"""

    playlist_subscribed = serializers.BooleanField(required=False)
    playlist_sort_order = serializers.ChoiceField(
        choices=["top", "bottom"], required=False
    )


class PlaylistListCustomPostSerializer(serializers.Serializer):
    """serialize list post custom playlist"""

    playlist_name = serializers.CharField()


class PlaylistCustomPostSerializer(serializers.Serializer):
    """serialize playlist custom action"""

    action = serializers.ChoiceField(
        choices=["create", "remove", "up", "down", "top", "bottom"]
    )
    video_id = serializers.CharField()


class PlaylistDeleteQuerySerializer(serializers.Serializer):
    """serialize playlist delete query params"""

    delete_videos = serializers.BooleanField(required=False)
