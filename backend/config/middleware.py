"""middleware"""

import logging
import time

from django.conf import settings
from stats.performance import record_api

API_LOG = logging.getLogger("channelvault.api")


class StartTimeMiddleware:
    """set start time header"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.monotonic()
        response = self.get_response(request)
        if (
            request.path_info.startswith("/api/")
            and not request.path_info.startswith(
                (
                    "/api/stats/performance/",
                    "/api/notification/",
                    "/api/health/",
                    "/api/ready/",
                )
            )
            and getattr(request, "user", None)
            and request.user.is_authenticated
        ):
            record_api(response.status_code, time.monotonic() - started)
        response["X-Start-Timestamp"] = settings.TA_START
        if response.status_code >= 400 and request.path_info.startswith(
            "/api/"
        ):
            # Some collection views use 404 for empty lists. Never log the
            # raw path, query, headers, body, or exception message.
            match = getattr(request, "resolver_match", None)
            level = (
                logging.ERROR
                if response.status_code >= 500
                else logging.WARNING
            )
            if response.status_code == 404 and request.method == "GET":
                level = logging.INFO
            API_LOG.log(
                level,
                "api_error status=%d method=%r view=%s",
                response.status_code,
                request.method,
                match.view_name if match else "unmatched",
            )
        return response
