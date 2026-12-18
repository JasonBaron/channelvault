"""all video API urls"""

from django.urls import path
from video import views
from video.audio import AudioExportView

urlpatterns = [
    path(
        "<slug:video_id>/audio/",
        AudioExportView.as_view(),
        name="api-audio-export",
    ),
    path("", views.VideoApiListView.as_view(), name="api-video-list"),
    path(
        "<slug:video_id>/",
        views.VideoApiView.as_view(),
        name="api-video",
    ),
    path(
        "<slug:video_id>/nav/",
        views.VideoApiNavView.as_view(),
        name="api-video-nav",
    ),
    path(
        "<slug:video_id>/progress/",
        views.VideoProgressView.as_view(),
        name="api-video-progress",
    ),
    path(
        "<slug:video_id>/comment/",
        views.VideoCommentView.as_view(),
        name="api-video-comment",
    ),
    path(
        "<slug:video_id>/similar/",
        views.VideoSimilarView.as_view(),
        name="api-video-similar",
    ),
]
