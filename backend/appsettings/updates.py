"""Administrative status and manual refresh of the selected release feed."""

from appsettings.src.updates import update_status
from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response


class UpdateView(ApiBaseView):
    """Only an explicit refresh or the scheduled job contacts GitHub."""

    permission_classes = [AdminOnly]

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(update_status(), headers={"Cache-Control": "no-store"})

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        return Response(update_status(refresh=True))
