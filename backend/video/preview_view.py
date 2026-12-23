"""Serve complete preview sets to authenticated viewers, never run FFmpeg."""

from common.src.file_paths import child_path
from common.views_base import ApiBaseView
from django.http import FileResponse, Http404
from drf_spectacular.utils import extend_schema
from video.audio import media_path
from video.src import storyboard


class PreviewView(ApiBaseView):
    @extend_schema(responses={200: bytes})
    def get(self, request, video_id, key, filename):
        if filename not in storyboard.FILES or not storyboard.ID.fullmatch(
            video_id
        ):
            raise Http404
        try:
            path = media_path(video_id)
            if not path:
                raise Http404
            actual = storyboard.available(video_id, path.parent.name)
            if not actual or actual != key:
                raise Http404
            name = "tiles.jpg" if filename == "tiles.jpg" else "track.vtt"
            file = child_path(storyboard.root(), actual, name).open("rb")
        except (OSError, ValueError) as exc:
            raise Http404 from exc
        mime = "text/vtt" if filename == "track.vtt" else "image/jpeg"
        return FileResponse(
            file,
            content_type=mime,
            headers={"Cache-Control": "private, no-store"},
        )
