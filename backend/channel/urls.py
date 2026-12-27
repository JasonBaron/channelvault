"""all channel API urls"""

from channel import views
from channel.comment_api import ChannelCommentsView
from channel.coverage_api import CoverageView
from channel.policy_api import PolicyView
from django.urls import path

urlpatterns = [
    path(
        "<slug:channel_id>/comments/",
        ChannelCommentsView.as_view(),
        name="channel-comments",
    ),
    path(
        "<slug:channel_id>/inventory/",
        CoverageView.as_view(),
        name="channel-inventory",
    ),
    path("policies/", PolicyView.as_view(), name="channel-policies"),
    path(
        "",
        views.ChannelApiListView.as_view(),
        name="api-channel-list",
    ),
    path(
        "search/",
        views.ChannelApiSearchView.as_view(),
        name="api-channel-search",
    ),
    path(
        "<slug:channel_id>/",
        views.ChannelApiView.as_view(),
        name="api-channel",
    ),
    path(
        "<slug:channel_id>/aggs/",
        views.ChannelAggsApiView.as_view(),
        name="api-channel-aggs",
    ),
    path(
        "<slug:channel_id>/nav/",
        views.ChannelNavApiView.as_view(),
        name="api-channel-nav",
    ),
]
