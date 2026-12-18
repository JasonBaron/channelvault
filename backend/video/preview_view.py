"""Serve complete preview sets to authenticated viewers, never run FFmpeg."""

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
            if not path or key != storyboard.available(
                video_id, path.parent.name
            ):
                raise Http404
            file = (storyboard.root() / key / filename).open("rb")
        except OSError as exc:
            raise Http404 from exc
        mime = "text/vtt" if filename == "track.vtt" else "image/jpeg"
        return FileResponse(
            file,
            content_type=mime,
            headers={"Cache-Control": "private, no-store"},
        )
