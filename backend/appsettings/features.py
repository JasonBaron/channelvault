"""Server-wide experiments. A missing marker always means off."""

from common.src.env_settings import EnvironmentSettings as Env
from common.src.file_paths import child_path
from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

TAKEOUT = "takeout_preview"
TRIALS = "compression_trials"
FEATURES = {
    TAKEOUT: "YouTube history and playlist preview",
    TRIALS: "Video compression trials (lossy samples only)",
}


def marker(key):
    if key not in FEATURES:
        raise ValueError("Unknown feature")
    name = TAKEOUT if key == TAKEOUT else TRIALS
    return child_path(Env.CACHE_DIR, "features", name)


def enabled(key):
    if key not in FEATURES:
        return False
    try:
        path = marker(key)
        return path.is_file() and not path.is_symlink()
    except (OSError, ValueError):
        return False


class FeatureFlagsView(ApiBaseView):
    """Manage named experiments without touching general settings."""

    permission_classes = [IsAuthenticated, AdminOnly]

    @extend_schema(responses={200: dict})
    def get(self, request):
        flags = {
            k: {"label": label, "enabled": enabled(k)}
            for k, label in FEATURES.items()
        }
        return Response(flags, headers={"Cache-Control": "private, no-store"})

    @extend_schema(request=dict, responses={200: dict})
    def patch(self, request):
        data = request.data
        if not (
            isinstance(data, dict)
            and data.keys() == {"key", "enabled"}
            and isinstance(data["key"], str)
            and data["key"] in FEATURES
            and isinstance(data["enabled"], bool)
        ):
            return Response({"error": "Invalid feature setting."}, status=400)
        key = data["key"]
        try:
            path = marker(key)
            if data["enabled"]:
                path.parent.mkdir(exist_ok=True)
                try:
                    path.touch(mode=0o600, exist_ok=False)
                except FileExistsError:
                    if not enabled(key):
                        raise OSError("Invalid feature marker") from None
            else:
                path.unlink(missing_ok=True)
        except (OSError, ValueError):
            return Response({"error": "Cannot save feature."}, status=503)
        if enabled(key) != data["enabled"]:
            return Response(
                {"error": "Reload settings and retry."}, status=409
            )
        return self.get(request)
