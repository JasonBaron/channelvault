"""Export the first supported audio track without updating library files."""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from common.src.env_settings import EnvironmentSettings as Env
from common.src.es_connect import ElasticWrap
from common.views_base import AdminOnly, ApiBaseView
from django.http import FileResponse
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

MAX_BYTES = 256 * 1024**2
FORMATS = {
    "aac": ("m4a", "audio/mp4"),
    "alac": ("m4a", "audio/mp4"),
    "opus": ("opus", "audio/ogg"),
}


def media_path(video_id):
    doc, code = ElasticWrap(f"ta_video/_doc/{video_id}").get()
    if code != 200:
        return None
    source = doc.get("_source", {})
    channel = source.get("channel", {}).get("channel_id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", channel):
        return None
    name = f"{channel}/{video_id}.mp4"
    if source.get("media_url") != name:
        return None
    path = Path(Env.MEDIA_DIR) / name
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    return path


def first_audio(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=8,
    )
    streams = json.loads(result.stdout).get("streams", [])
    return FORMATS.get(streams[0].get("codec_name")) if streams else None


def export_audio(path):
    fmt = first_audio(path)
    if not fmt:
        return Response(
            {"error": "No supported AAC, ALAC or Opus track."}, status=422
        )
    ext, mime = fmt
    if shutil.disk_usage(Env.CACHE_DIR).free < MAX_BYTES * 2:
        return Response({"error": "Not enough free cache space."}, status=507)
    with tempfile.TemporaryDirectory(dir=Env.CACHE_DIR) as tmp:
        target = Path(tmp) / ("audio." + ext)
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-map_chapters",
                "-1",
                "-map_metadata",
                "-1",
                "-c:a",
                "copy",
                "-fs",
                str(MAX_BYTES + 1024**2),
                str(target),
            ],
            timeout=45,
            check=True,
            capture_output=True,
        )
        size = target.stat().st_size
        if not size or size >= MAX_BYTES:
            return Response(
                {"error": "Empty track or export exceeded 256 MiB."},
                status=422,
            )
        response = FileResponse(
            target.open("rb"),
            as_attachment=True,
            filename=f"{path.stem}.{ext}",
            content_type=mime,
        )
        response["Cache-Control"] = "private, no-store"
        return response


class AudioExportView(ApiBaseView):
    permission_classes = [AdminOnly]

    @extend_schema(request=None, responses={200: bytes})
    def post(self, request, video_id):
        path = media_path(video_id)
        if not path:
            return Response({"error": "Media file unavailable."}, status=404)
        try:
            return export_audio(path)
        except (OSError, subprocess.SubprocessError, ValueError):
            return Response(
                {"error": "Audio export failed or timed out."}, status=422
            )
