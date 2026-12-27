"""all stats API views"""

from common.serializers import ErrorResponseSerializer
from common.views_base import AdminOnly, ApiBaseView, check_admin
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from stats.serializers import (
    ActivitySerializer,
    BiggestChannelItemSerializer,
    BiggestChannelQuerySerializer,
    ChannelStatsSerializer,
    DownloadHistItemSerializer,
    DownloadStatsSerializer,
    HistoryQuerySerializer,
    HistorySerializer,
    PlaylistStatsSerializer,
    VideoStatsSerializer,
    WatchStatsSerializer,
)
from stats.src.activity import library_activity
from stats.src.aggs import (
    BiggestChannel,
    Channel,
    Download,
    DownloadHist,
    Playlist,
    Video,
    WatchProgress,
)
from stats.src.history import history_report
from video.models import PlexPlayback


class StatVideoView(ApiBaseView):
    """resolves to /api/stats/video/
    GET: return video stats
    """

    @extend_schema(responses=VideoStatsSerializer())
    def get(self, request):
        """get video stats"""
        # pylint: disable=unused-argument
        serializer = VideoStatsSerializer(Video().process())

        return Response(serializer.data)


class StatChannelView(ApiBaseView):
    """resolves to /api/stats/channel/
    GET: return channel stats
    """

    @extend_schema(responses=ChannelStatsSerializer())
    def get(self, request):
        """get channel stats"""
        # pylint: disable=unused-argument
        serializer = ChannelStatsSerializer(Channel().process())

        return Response(serializer.data)


class StatPlaylistView(ApiBaseView):
    """resolves to /api/stats/playlist/
    GET: return playlist stats
    """

    @extend_schema(responses=PlaylistStatsSerializer())
    def get(self, request):
        """get playlist stats"""
        # pylint: disable=unused-argument
        serializer = PlaylistStatsSerializer(Playlist().process())

        return Response(serializer.data)


class StatDownloadView(ApiBaseView):
    """resolves to /api/stats/download/
    GET: return download stats
    """

    @extend_schema(responses=DownloadStatsSerializer())
    def get(self, request):
        """get download stats"""
        # pylint: disable=unused-argument
        serializer = DownloadStatsSerializer(Download().process())

        return Response(serializer.data)


class StatWatchProgress(ApiBaseView):
    """resolves to /api/stats/watch/
    GET: return watch/unwatch progress stats
    """

    @extend_schema(responses=WatchStatsSerializer())
    def get(self, request):
        """get watched stats"""
        plex = dict(
            PlexPlayback.objects.filter(
                user=request.user, plays__gt=0
            ).values_list("video_id", "plays")
        )
        progress = WatchProgress()
        if plex:
            progress.include_plex(list(plex))
        result = progress.process()
        if result and plex:
            result["plex_plays"] = sum(plex.values())
        serializer = WatchStatsSerializer(result)
        return Response(
            serializer.data, headers={"Cache-Control": "private, no-store"}
        )


class StatDownloadHist(ApiBaseView):
    """resolves to /api/stats/downloadhist/
    GET: return download video count histogram for last days
    """

    @extend_schema(responses=DownloadHistItemSerializer(many=True))
    def get(self, request):
        """get download hist items"""
        # pylint: disable=unused-argument
        download_items = DownloadHist().process()
        serializer = DownloadHistItemSerializer(download_items, many=True)

        return Response(serializer.data)


class StatBiggestChannel(ApiBaseView):
    """resolves to /api/stats/biggestchannels/
    GET: return biggest channels
    param: order
    """

    @extend_schema(
        responses={
            200: OpenApiResponse(BiggestChannelItemSerializer(many=True)),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="Bad request"
            ),
        },
    )
    def get(self, request):
        """get biggest channels stats"""
        query_serializer = BiggestChannelQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)
        validated_query = query_serializer.validated_data
        order = validated_query["order"]

        channel_items = BiggestChannel(order).process()
        serializer = BiggestChannelItemSerializer(channel_items, many=True)

        return Response(serializer.data)


class StatActivity(ApiBaseView):
    """Authenticated dashboard data, with admin-only volume and schedule."""

    @extend_schema(
        responses={200: ActivitySerializer, 503: ErrorResponseSerializer}
    )
    def get(self, request):
        """Return the last 90 calendar days and 24 rolling hours."""
        data = library_activity(check_admin(request.user))
        if data is None:
            return Response({"error": "Activity unavailable"}, status=503)
        return Response(ActivitySerializer(data).data)


class StatHistory(ApiBaseView):
    """Admin-only download history. Does not read current queue state."""

    permission_classes = [AdminOnly]

    @extend_schema(
        parameters=[HistoryQuerySerializer()],
        responses=HistorySerializer(),
    )
    def get(self, request):
        """Return persisted results and available daily windows."""
        query = HistoryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = history_report(**query.validated_data)
        return Response(HistorySerializer(data).data)
