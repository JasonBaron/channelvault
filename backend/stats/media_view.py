"""Inspect a cached storage report or request a fresh one."""

from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from stats.src import media_audit
from stats.tasks import audit_library


class MediaAuditView(ApiBaseView):
    permission_classes = [AdminOnly]

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(media_audit.status())

    @extend_schema(request=None, responses={202: dict})
    def post(self, request):
        return Response(media_audit.enqueue(audit_library), status=202)
