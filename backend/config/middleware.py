"""middleware"""

import logging

from django.conf import settings

API_LOG = logging.getLogger("channelvault.api")


class StartTimeMiddleware:
    """set start time header"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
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
