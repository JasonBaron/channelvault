"""Admin-only media processing controls."""

from appsettings import features
from channel.src.policies import Conflict, InputError, read_book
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
        trials_enabled = features.enabled(features.TRIALS)
        with queue.state(False) as data:
            data.pop("plex_baselines", None)
            data.pop("plex_pushed", None)
            plan = data["plan"]
            data["jobs"] = [
                {k: v for k, v in job.items() if k != "fingerprint"}
                for job in data["jobs"]
                if trials_enabled
            ]
        return Response(
            {
                **data,
                "trials_enabled": trials_enabled,
                **hardware.inspect(),
                "groups": list(GROUPS),
                "profiles": {
                    k: v["name"] for k, v in book["profiles"].items()
                },
                "zone": str(timezone.get_default_timezone()),
                "open": queue.open_now(plan),
            },
            headers={"Cache-Control": "private, no-store"},
        )

    @extend_schema(request=dict, responses={200: dict})
    def post(self, request):
        action = (
            request.data.get("action")
            if isinstance(request.data, dict)
            else None
        )
        if action in (
            "add",
            "hold",
            "resume",
            "cancel",
        ) and not features.enabled(features.TRIALS):
            return Response({"error": "Trials are disabled."}, status=404)
        try:
            if action == "test-encoders":
                return check_encoders()
            message = None
            if action in ("previews", "preview-add", "preview-remove"):
                message = previews.submit(request.data)
            else:
                queue.submit(
                    request.data,
                    [d["id"] for d in hardware.inspect()["devices"]],
                    read_book()["profiles"],
                )
        except InputError as exc:
            return Response({"error": exc.public_message}, status=400)
        except ValueError:
            return Response(
                {"error": "Invalid processing request."}, status=400
            )
        except Conflict:
            return Response(
                {"error": "Plan changed elsewhere. Reload before saving."},
                status=409,
            )
        except (RequestException, OSError):
            return Response({"error": "Library unavailable."}, status=503)
        _dispatch()
        return Response({"ok": True, "message": message})


def _dispatch():
    try:
        process_media.apply_async(expires=55, retry=False)
    except Exception:
        queue.LOG.exception("Immediate dispatch failed. Beat will retry.")


def check_encoders():
    with queue.lock("runner", False) as acquired:
        if not acquired:
            raise InputError(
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
