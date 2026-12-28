"""all playlist API urls"""

from django.urls import path
from playlist import views
from playlist.management_api import RemoveImportView, VisibilityView
from playlist.sync import PlaylistSyncView

urlpatterns = [
    path(
        "<slug:playlist_id>/sync/",
        PlaylistSyncView.as_view(),
        name="api-playlist-sync",
    ),
    path(
        "<slug:playlist_id>/resume/",
        views.PlaylistResumeView.as_view(),
        name="api-playlist-resume",
    ),
    path("visibility/", VisibilityView.as_view(), name="playlist-visibility"),
    path(
        "<slug:playlist_id>/remove/",
        RemoveImportView.as_view(),
        name="playlist-remove-import",
    ),
    path(
        "",
        views.PlaylistApiListView.as_view(),
        name="api-playlist-list",
    ),
    path(
        "filters/channels/",
        views.PlaylistChannelsView.as_view(),
        name="api-playlist-channels",
    ),
    path(
        "custom/",
        views.PlaylistCustomApiListView.as_view(),
        name="api-custom-playlist-list",
    ),
    path(
        "custom/<slug:playlist_id>/",
        views.PlaylistCustomApiView.as_view(),
        name="api-custom-playlist",
    ),
    path(
        "<slug:playlist_id>/missing/<slug:video_id>/",
        views.PlaylistMissingView.as_view(),
        name="api-playlist-missing-single",
    ),
    path(
        "<slug:playlist_id>/missing/",
        views.PlaylistMissingView.as_view(),
        name="api-playlist-missing",
    ),
    path(
        "<slug:playlist_id>/",
        views.PlaylistApiView.as_view(),
        name="api-playlist",
    ),
]
