"""
Functionality:
- Handle manual import task
- Scan and identify media files in import folder
- Process import media files
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from appsettings.src.config import AppConfig
from common.src.archive import archive_file, identity
from common.src.env_settings import EnvironmentSettings
from common.src.file_paths import child_path, indexed_video, media_id
from common.src.helper import ignore_filelist
from common.src.staging import stage_folder
from download.src.queue_interact import PendingInteract
from download.src.thumbnails import ThumbManager
from PIL import Image
from video.src.comments import Comments
from video.src.index import YoutubeVideo
from video.src.meta_embed import IndexFromEmbed
from yt_dlp.utils import ISO639Utils


class ImportFolderScanner:
    """import and indexing existing video files
    - identify all media files belonging to a video
    - identify youtube id
    - convert if needed
    """

    CACHE_DIR = EnvironmentSettings.CACHE_DIR
    IMPORT_DIR = os.path.join(CACHE_DIR, "import")

    """All extensions should be in lowercase until better handling is in place.
    Described in Issue #502.
    """
    EXT_MAP = {
        "media": [".mp4", ".mkv", ".webm"],
        "metadata": [".json"],
        "thumb": [".jpg", ".png", ".webp"],
        "subtitle": [".vtt"],
    }

    def __init__(
        self,
        task=False,
        ignore_error: bool = False,
        prefer_local: bool = False,
    ):
        self.task = task
        self.to_import = False
        self.ignore_error = ignore_error
        self.prefer_local = prefer_local

    def scan(self):
        """scan and match media files"""
        if self.task:
            self.task.send_progress(["Scanning your import folder."])

        all_files = self.get_all_files()
        self.match_files(all_files)
        self.process_videos()

        return self.to_import

    def get_all_files(self):
        """get all files in /import"""
        rel_paths = ignore_filelist(os.listdir(self.IMPORT_DIR))
        all_files = [os.path.join(self.IMPORT_DIR, i) for i in rel_paths]
        all_files.sort()

        return all_files

    @staticmethod
    def _get_template():
        """base dict for video"""
        return {
            "media": False,
            "video_id": False,
            "metadata": False,
            "thumb": False,
            "subtitle": [],
        }

    def match_files(self, all_files):
        """loop through all files, join what matches"""
        # Sorting alone can interleave Clip.png and Clip.name.mp4.
        # Only a media file starts an import. Leave orphan sidecars alone.
        groups = {
            stem: self._get_template()
            for stem, ext in map(os.path.splitext, all_files)
            if ext.lower() in self.EXT_MAP["media"]
        }
        for file_path in all_files:
            base_name, ext = self._detect_base_name(file_path, groups)
            key, file_path = self._detect_type(file_path, ext)
            if not key or base_name not in groups:
                continue

            current_video = groups[base_name]
            if key == "subtitle":
                current_video["subtitle"].append(file_path)
            else:
                current_video[key] = file_path

        self.to_import = list(groups.values())

    def _detect_base_name(self, file_path, media_stems):
        """extract base_name and ext for matching"""
        base_name_raw, ext = os.path.splitext(file_path)
        base_name, ext2 = os.path.splitext(base_name_raw)

        # Prefer an exact media stem. yt-dlp treats the first two
        # letters of ordinary words like ".name" as a language code.
        if base_name_raw in media_stems:
            return base_name_raw, ext
        if ext.lower() == ".json" and ext2 == ".info":
            return base_name, ext
        if ext.lower() == ".vtt" and ext2 and ISO639Utils.short2long(ext2[1:]):
            return base_name, ext

        return base_name_raw, ext

    def _detect_type(self, file_path, ext):
        """detect metadata type for file"""

        for key, value in self.EXT_MAP.items():
            if ext.lower() in value:
                return key, file_path

        return False, False

    def process_videos(self):
        """loop through all videos"""
        config = AppConfig().config
        for idx, current_video in enumerate(self.to_import):
            if not current_video["media"]:
                print(f"{current_video}: no matching media file found.")
                raise ValueError

            if self.task:
                self._notify(idx, current_video)

            self._detect_youtube_id(current_video)
            self._dump_thumb(current_video)
            self._convert_thumb(current_video)
            self._get_subtitles(current_video)
            self._import_video(current_video, config)

    def _import_video(self, current_video, config):
        """Keep the original until the converted video has been archived."""
        source = Path(current_video["media"])
        original = identity(source)
        if source.suffix.lower() == ".mp4":
            self._run_import(current_video, config)
            return

        with stage_folder(source.parent, "import") as folder:
            converted = str(Path(folder) / "converted.mp4")
            self._convert_video(str(source), converted)
            if identity(source) != original:
                raise ValueError("Import source changed during conversion")
            archived = self._run_import(
                dict(current_video, media=converted), config
            )
            if archived and identity(source) == original:
                source.unlink()

    def _run_import(self, current_video, config):
        return ManualImport(
            current_video,
            config,
            ignore_error=self.ignore_error,
            prefer_local=self.prefer_local,
        ).run()

    def _notify(self, idx, current_video):
        """send notification back to task"""
        filename = os.path.split(current_video["media"])[-1]
        if len(filename) > 50:
            filename = filename[:50] + "..."

        message = [
            f"Import queue processing video {idx + 1}/{len(self.to_import)}",
            filename,
        ]
        progress = (idx + 1) / len(self.to_import)
        self.task.send_progress(message, progress=progress)

    def _detect_youtube_id(self, current_video):
        """find video id from filename or json"""
        youtube_id = self._extract_id_from_filename(current_video["media"])
        if youtube_id:
            current_video["video_id"] = youtube_id
            return

        youtube_id = self._extract_id_from_json(current_video["metadata"])
        if youtube_id:
            current_video["video_id"] = youtube_id
            return

        raise ValueError("failed to find video id")

    @staticmethod
    def _extract_id_from_filename(file_name):
        """
        look at the file name for the youtube id
        expects filename ending in [<youtube_id>].<ext>
        """
        base_name, _ = os.path.splitext(file_name)

        # yt-dlp default like [youtubeid]
        id_search = re.search(r"\[([a-zA-Z0-9_-]{11})\]$", base_name)
        if id_search:
            youtube_id = id_search.group(1)
            return youtube_id

        file_name_search = re.search(r"([a-zA-Z0-9_-]{11})$", base_name)
        if file_name_search:
            youtube_id = file_name_search.group(1)
            return youtube_id

        print(f"id extraction failed from filename: {file_name}")

        return False

    def _extract_id_from_json(self, json_file: str | bool) -> str | None:
        """open json file and extract id"""
        if not json_file or not isinstance(json_file, str):
            return None

        json_path = os.path.join(self.CACHE_DIR, "import", json_file)
        with open(json_path, "r", encoding="utf-8") as f:
            json_content = f.read()

        youtube_id = json.loads(json_content)["id"]

        return youtube_id

    def _dump_thumb(self, current_video):
        """extract embedded thumb before converting"""
        if current_video["thumb"]:
            return

        media_path = current_video["media"]
        _, ext = os.path.splitext(media_path)

        new_path = False
        if ext == ".mkv":
            idx, thumb_type = self._get_mkv_thumb_stream(media_path)
            if idx is not None:
                new_path = self.dump_mpv_thumb(media_path, idx, thumb_type)

        elif ext == ".mp4":
            thumb_type = self.get_mp4_thumb_type(media_path)
            if thumb_type:
                new_path = self.dump_mp4_thumb(media_path, thumb_type)

        if new_path:
            current_video["thumb"] = new_path

    def _get_mkv_thumb_stream(self, media_path):
        """get stream idx of thumbnail for mkv files"""
        streams = self._get_streams(media_path)
        attachments = [
            i for i in streams["streams"] if i["codec_type"] == "attachment"
        ]

        for idx, stream in enumerate(attachments):
            tags = stream["tags"]
            if "mimetype" in tags and tags["filename"].startswith("cover"):
                _, ext = os.path.splitext(tags["filename"])
                return idx, ext

        return None, None

    @staticmethod
    def dump_mpv_thumb(media_path, idx, thumb_type):
        """write cover to disk for mkv"""
        stem, _ = os.path.splitext(media_path)
        new_path = f"{stem}{thumb_type}"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "quiet",
                f"-dump_attachment:t:{idx}",
                new_path,
                "-i",
                media_path,
            ],
            check=False,
        )

        return new_path

    def get_mp4_thumb_type(self, media_path):
        """detect filetype of embedded thumbnail"""
        streams = self._get_streams(media_path)

        for stream in streams["streams"]:
            if stream["codec_name"] in ["png", "jpg", "mjpeg"]:
                return stream["codec_name"]

        return False

    def _convert_thumb(self, current_video):
        """convert all thumbnails to jpg"""
        if not current_video["thumb"]:
            return

        thumb_path = current_video["thumb"]

        base_path, ext = os.path.splitext(thumb_path)
        if ext == ".jpg":
            return

        new_path = f"{base_path}.jpg"
        with Image.open(thumb_path) as img:
            img.convert("RGB").save(new_path)

        os.remove(thumb_path)
        current_video["thumb"] = new_path

    def _get_subtitles(self, current_video):
        """find all subtitles in media file"""
        if current_video["subtitle"]:
            return

        media_path = current_video["media"]
        streams = self._get_streams(media_path)
        base_path, ext = os.path.splitext(media_path)

        if ext == ".webm":
            print(f"{media_path}: subtitle extract from webm not supported")
            return

        for idx, stream in enumerate(streams["streams"]):
            if stream["codec_type"] == "subtitle":
                lang = ISO639Utils.long2short(stream["tags"]["language"])
                sub_path = f"{base_path}.{lang}.vtt"
                self._dump_subtitle(idx, media_path, sub_path)
                current_video["subtitle"].append(sub_path)

    @staticmethod
    def _dump_subtitle(idx, media_path, sub_path):
        """extract subtitle from media file"""
        subprocess.run(
            ["ffmpeg", "-i", media_path, "-map", f"0:{idx}", sub_path],
            check=True,
        )

    @staticmethod
    def _get_streams(media_path):
        """return all streams from media_path"""
        streams_raw = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-print_format",
                "json",
                media_path,
            ],
            capture_output=True,
            check=True,
        )
        streams = json.loads(streams_raw.stdout.decode())

        return streams

    @staticmethod
    def dump_mp4_thumb(media_path, thumb_type):
        """save cover to disk"""
        stem, _ = os.path.splitext(media_path)
        new_path = f"{stem}.{thumb_type}"

        subprocess.run(
            [
                "ffmpeg",
                "-i",
                media_path,
                "-map",
                "0:v",
                "-map",
                "-0:V",
                "-c",
                "copy",
                new_path,
            ],
            check=True,
        )

        return new_path

    def _convert_video(self, current_path, new_path):
        """Reject failed encodes and missing video streams."""
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-xerror",
                "-loglevel",
                "warning",
                "-i",
                current_path,
                new_path,
            ],
            check=True,
        )
        streams = self._get_streams(new_path)["streams"]
        if not any(
            stream["codec_type"] == "video"
            and not stream.get("disposition", {}).get("attached_pic")
            and float(stream.get("duration") or 0) > 0
            for stream in streams
        ):
            raise ValueError("Cannot verify converted video")


class ManualImport:
    """import single identified video"""

    def __init__(
        self, current_video, config, ignore_error: bool, prefer_local: bool
    ):
        self.current_video = current_video
        self.config = config
        self.ignore_error: bool = ignore_error
        self.prefer_local: bool = prefer_local

    def run(self) -> bool:
        """Return true only once the media was archived."""
        json_data = None
        if self.prefer_local:
            # embedded first
            json_data = IndexFromEmbed(
                self.current_video["media"],
                use_user_conf=False,
                config=self.config,
            ).run_index()
            if json_data:
                self._cleanup()
                return True

        try:
            json_data = self.index_metadata()
        except ValueError as err:
            json_data = IndexFromEmbed(
                self.current_video["media"],
                use_user_conf=False,
                config=self.config,
            ).run_index()
            if not json_data and not self.ignore_error:
                raise ValueError from err

            if json_data:
                self._cleanup()
                return True

        if not json_data:
            return False

        self._move_to_archive(json_data)
        self._cleanup()

        Comments(self.current_video["video_id"]).build_json(upload=True)
        YoutubeVideo(self.current_video["video_id"]).embed_metadata()
        return True

    def index_metadata(self) -> dict | None:
        """get metadata from yt or json"""
        video_id = self.current_video["video_id"]
        video = YoutubeVideo(video_id)

        try:
            video.build_json(
                youtube_meta_overwrite=self._get_info_json(),
                media_path=self.current_video["media"],
            )
        except Exception as exc:  # pylint: disable=broad-except
            raise ValueError(
                f"[{video_id}] metadata build failed: {exc}"
            ) from exc

        if not video.json_data:
            message = f"[{video_id}]: no video remote data extracted"
            print(message)

            raise ValueError(message)

        video.check_subtitles(subtitle_files=self.current_video["subtitle"])
        video.upload_to_es()

        if video.offline_import and self.current_video["thumb"]:
            old_path = self.current_video["thumb"]
            thumbs = ThumbManager(video_id)
            new_path = thumbs.vid_thumb_path(absolute=True, create_folder=True)
            shutil.move(old_path, new_path, copy_function=shutil.copyfile)
        else:
            url = video.json_data["vid_thumb_url"]
            ThumbManager(video_id).download_video_thumb(url)

        return video.json_data

    def _get_info_json(self):
        """read info_json from file"""
        if not self.current_video["metadata"]:
            return False

        with open(self.current_video["metadata"], "r", encoding="utf-8") as f:
            info_json = json.loads(f.read())

        return info_json

    def _move_to_archive(self, json_data):
        """move identified media file to archive"""
        root = EnvironmentSettings.MEDIA_DIR
        video_id = self.current_video["video_id"]
        target = indexed_video(root, json_data, video_id)
        for old_path in self.current_video["subtitle"]:
            lang = media_id(Path(old_path).stem.split(".")[-1])
            archive_file(
                old_path,
                child_path(root, target.parent.name, f"{video_id}.{lang}.vtt"),
            )
        archive_file(self.current_video["media"], target)

    def _cleanup(self):
        """cleanup leftover files, clean up from queue"""
        meta_data = self.current_video["metadata"]
        if meta_data and os.path.exists(meta_data):
            os.remove(meta_data)

        thumb = self.current_video["thumb"]
        if thumb and os.path.exists(thumb):
            os.remove(thumb)

        for subtitle_file in self.current_video["subtitle"]:
            if os.path.exists(subtitle_file):
                os.remove(subtitle_file)

        video_id = self.current_video["video_id"]
        PendingInteract(youtube_id=video_id).delete_item(print_error=False)
