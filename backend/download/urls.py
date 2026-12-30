"""all download API urls"""

from django.urls import path
from download import views

urlpatterns = [
    path("", views.DownloadApiListView.as_view(), name="api-download-list"),
    path(
        "aggs/",
        views.DownloadAggsApiView.as_view(),
        name="api-download-aggs",
    ),
    path(
        "<slug:video_id>/now/",
        views.ImmediateVideoView.as_view(),
        name="download-video-now",
    ),
    path("order/", views.ScheduledOrderView.as_view(), name="scheduled-order"),
    path(
        "<slug:video_id>/",
        views.DownloadApiView.as_view(),
        name="api-download",
    ),
]
