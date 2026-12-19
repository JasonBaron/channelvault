"""The browser compares exports locally. No upload or write route."""

from appsettings.features import TAKEOUT, enabled
from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import extend_schema
from requests import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from stats.src.takeout import inventory


class TakeoutInventoryView(ApiBaseView):
    permission_classes = [IsAuthenticated, AdminOnly]

    @extend_schema(responses={200: dict})
    def get(self, request):
        if not enabled(TAKEOUT):
            return Response({"error": "Preview disabled."}, status=404)
        try:
            states = inventory()
        except (RequestException, KeyError, ValueError, TypeError):
            return Response(
                {"error": "Could not verify the full library."}, status=503
            )
        return Response(
            {"states": states}, headers={"Cache-Control": "private, no-store"}
        )
