"""all stats API urls"""

from django.urls import path
from stats import performance, views
from stats.media_view import MediaAuditView
from stats.processing_view import ProcessingView
from stats.takeout_view import TakeoutInventoryView

urlpatterns = [
    path(
        "performance/live/",
        performance.LiveView.as_view(),
        name="api-performance-live",
    ),
    path(
        "performance/",
        performance.PerformanceView.as_view(),
        name="api-performance",
    ),
    path(
        "performance/sample/",
        performance.SampleView.as_view(),
        name="api-performance-sample",
    ),
    path("takeout/", TakeoutInventoryView.as_view(), name="api-takeout"),
    path("processing/", ProcessingView.as_view(), name="api-processing"),
    path("media-audit/", MediaAuditView.as_view(), name="api-media-audit"),
    path("history/", views.StatHistory.as_view(), name="api-stats-history"),
    path("activity/", views.StatActivity.as_view(), name="api-stats-activity"),
    path(
        "video/",
        views.StatVideoView.as_view(),
        name="api-stats-video",
    ),
    path(
        "channel/",
        views.StatChannelView.as_view(),
        name="api-stats-channel",
    ),
    path(
        "playlist/",
        views.StatPlaylistView.as_view(),
        name="api-stats-playlist",
    ),
    path(
        "download/",
        views.StatDownloadView.as_view(),
        name="api-stats-download",
    ),
    path(
        "watch/",
        views.StatWatchProgress.as_view(),
        name="api-stats-watch",
    ),
    path(
        "downloadhist/",
        views.StatDownloadHist.as_view(),
        name="api-stats-downloadhist",
    ),
    path(
        "biggestchannels/",
        views.StatBiggestChannel.as_view(),
        name="api-stats-biggestchannels",
    ),
]
