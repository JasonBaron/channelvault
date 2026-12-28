"""Paginated channel choices for the playlist and library filters."""

from common.src.es_connect import ElasticWrap
from common.views_base import ApiBaseView
from drf_spectacular.utils import extend_schema
from requests.exceptions import RequestException
from rest_framework import serializers
from rest_framework.response import Response


class ChannelChoiceQuerySerializer(serializers.Serializer):
    """Cursor for the channel picker."""

    after = serializers.CharField(required=False)


class ChannelChoiceSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()


class ChannelChoicesSerializer(serializers.Serializer):
    channels = ChannelChoiceSerializer(many=True)
    after = serializers.CharField(allow_null=True)


class ChannelChoicesView(ApiBaseView):
    """Resolve names from the most recent document in each ID bucket."""

    index: str
    id_field: str
    name_field: str
    date_field: str
    page_size = 250

    @extend_schema(
        parameters=[ChannelChoiceQuerySerializer],
        responses={200: ChannelChoicesSerializer},
    )
    def get(self, request):
        params = ChannelChoiceQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        # Use stable IDs even when owners rename or share a display name.
        groups = {
            "size": self.page_size,
            "sources": [{"id": {"terms": {"field": self.id_field}}}],
        }
        if cursor := params.validated_data.get("after"):
            groups["after"] = {"id": cursor}

        latest = {
            "size": 1,
            "_source": [self.name_field],
            "sort": [{self.date_field: "desc"}],
        }
        query = {
            "size": 0,
            "aggs": {
                "owners": {
                    "composite": groups,
                    "aggs": {"latest": {"top_hits": latest}},
                }
            },
        }
        unavailable = Response(
            {"error": "Could not load channels."}, status=503
        )
        try:
            result, code = ElasticWrap(f"{self.index}/_search").get(
                data=query, timeout=5
            )
        except RequestException:
            return unavailable
        if (
            code != 200
            or result.get("timed_out")
            or result.get("_shards", {}).get("failed")
        ):
            return unavailable
        owners = result.get("aggregations", {}).get("owners")
        if not owners or "buckets" not in owners:
            return unavailable
        channels = []
        for bucket in owners["buckets"]:
            cid = bucket["key"]["id"]
            if not cid:
                continue
            source = bucket["latest"]["hits"]["hits"][0]["_source"]
            for field in self.name_field.split("."):
                source = (source or {}).get(field)
            channels.append({"id": cid, "name": source or cid})
        after = owners.get("after_key", {}).get("id")
        if len(owners["buckets"]) < groups["size"]:
            after = None
        return Response({"channels": channels, "after": after})
