"""Admin-only media processing controls."""

from channel.src.policies import Conflict, read_book
from common.views_base import AdminOnly, ApiBaseView
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from requests import RequestException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from stats.src import hardware, previews
from stats.src import processing as queue
from stats.src.processing_groups import GROUPS, search
from stats.tasks import process_media


class ProcessingView(ApiBaseView):
    permission_classes = [IsAuthenticated, AdminOnly]

    @extend_schema(responses={200: dict})
    def get(self, request):
        book = read_book()
        if "q" in request.query_params:
            try:
                rows = search(request.query_params["q"].strip(), book)
                return Response({"rows": rows, "revision": book["revision"]})
            except (ValueError, RequestException):
                return Response(
                    {"error": "Library search unavailable."}, status=503
                )
        with queue.state(False) as data:
            plan = data["plan"]
            data["jobs"] = [
                {k: v for k, v in job.items() if k != "fingerprint"}
                for job in data["jobs"]
            ]
        return Response(
            {
                **data,
                **hardware.inspect(),
                "groups": list(GROUPS),
                "profiles": {
                    k: v["name"] for k, v in book["profiles"].items()
                },
                "zone": str(timezone.get_default_timezone()),
                "open": queue.open_now(plan),
            }
        )

    @extend_schema(request=dict, responses={200: dict})
    def post(self, request):
        try:
            if (
                isinstance(request.data, dict)
                and request.data.get("action") == "test-encoders"
            ):
                with queue.lock("runner", False) as acquired:
                    if not acquired:
                        raise ValueError(
                            "Processing is busy. Try after the current batch."
                        )
                    results = hardware.inspect(force=True)
                cards = results["devices"][1:]
                passed = sum(d["status"] == "passed" for d in cards)
                message = (
                    f"HEVC check passed on {passed} of {len(cards)} GPUs."
                    if cards
                    else results["gpu_warning"]
                )
                return Response({"ok": True, "message": message})
            message = None
            if isinstance(request.data, dict) and request.data.get(
                "action"
            ) in ("previews", "preview-add", "preview-remove"):
                message = previews.submit(request.data)
            else:
                queue.submit(
                    request.data,
                    [d["id"] for d in hardware.inspect()["devices"]],
                    read_book()["profiles"],
                )
        except ValueError as e:
            return Response({"error": str(e)}, status=400)
        except Conflict:
            return Response(
                {"error": "Plan changed elsewhere. Reload before saving."},
                status=409,
            )
        except (RequestException, OSError):
            return Response({"error": "Library unavailable."}, status=503)
        try:
            process_media.apply_async(expires=55, retry=False)
        except Exception:
            queue.LOG.exception("Immediate dispatch failed. Beat will retry.")
        return Response({"ok": True, "message": message})
