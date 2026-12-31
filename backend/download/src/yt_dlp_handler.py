"""
functionality:
- handle yt_dlp
- build options and post processor
- download video files
- move to archive
"""

import os
from datetime import datetime
from time import monotonic

from appsettings.src.config import AppConfig
from channel.src import admission, policies
from channel.src.index import YoutubeChannel
from common.src.archive import archive_file
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap, IndexPaginate
from common.src.file_paths import child_path, indexed_video, video_path
from common.src.helper import (
    get_channel_overwrites,
    get_playlists,
    ignore_filelist,
    rand_sleep,
)
from common.src.ta_redis import RedisQueue
from common.src.urlparser import ParsedURLType
from download.src import channel_order, scheduled
from download.src.history import Attempt, failure_reason, observe_window
from download.src.queue import PendingList
from download.src.queue_interact import PendingInteract
from download.src.yt_dlp_base import YtWrap
from playlist.src.index import YoutubePlaylist
from playlist.src.refresh import due_ids
from task.src.download_window import download_window
from task.src.job_log import record
from video.src.comments import CommentList
from video.src.constants import VideoTypeEnum
from video.src.index import YoutubeVideo, index_new_video


class DownloaderBase:
    """base class for shared config"""

    CACHE_DIR = EnvironmentSettings.CACHE_DIR
    MEDIA_DIR = EnvironmentSettings.MEDIA_DIR
    CHANNEL_QUEUE = "download:channel"
    PLAYLIST_QUEUE = "download:playlist:full"
    PLAYLIST_QUICK = "download:playlist:quick"
    VIDEO_QUEUE = "download:video"

    def __init__(self, task=None):
        self.task = task
        self.config = AppConfig().config
        self.channel_overwrites = get_channel_overwrites()
        self.now = int(datetime.now().timestamp())


class VideoDownloader(DownloaderBase):
    """handle the video download functionality"""

    policy_start = None
    rotating = False
    immediate = None
    interrupted_id = None
    recovering = False
    resume_candidate = None

    def __init__(self, task=False):
        super().__init__(task)
        self.obs = False
        self._build_obs()

    def _requested_video(self):
        if self.immediate and not self.task.is_stopped():
            return self.immediate.take()
        return None

    def run_queue(self, auto_only=False) -> tuple[int, int]:
        """setup download queue in redis loop until no more items"""
        self.paused_channels = set()
        self.skipped_ids = set()
        downloaded = immediate_saved = 0
        failed = 0
        observed = None
        while True:
            if video := self._requested_video():
                immediate_saved += self.run_followup(video)
                continue
            window = download_window()
            if window and not window["open"]:
                if not downloaded and not failed:
                    return immediate_saved, 0
                break
            observed = observe_window(window, observed)
            video_data = self._get_next(auto_only)
            if self.task.is_stopped() or not video_data:
                self._reset_auto()
                break

            if downloaded > 0:
                rand_sleep(self.config)
                window = download_window()
                if self.task.is_stopped() or (window and not window["open"]):
                    break
                observed = observe_window(window, observed)

            if self._window_closed(video_data["channel_id"]):
                continue
            saved, immediate, errors = self._run_selected(video_data, observed)
            downloaded += saved
            immediate_saved += immediate
            failed += errors

        self._post_process(downloaded, failed)

        return downloaded + immediate_saved, failed

    def _run_selected(self, video_data, observed):
        """Return regular saves, immediate saves and failures."""
        # Re-select if an operator reordered during pacing.
        if hasattr(self, "order_revision") and (
            self.order_revision != scheduled.read()["revision"]
        ):
            return 0, 0, 0
        # A request may have arrived during selection or pacing.
        if self.immediate:
            if video := self.immediate.take(video_data["youtube_id"]):
                return 0, self.run_followup(video), 0
        if self.resume_candidate == video_data["youtube_id"]:
            self.resume_candidate = None
            if self._already_archived(video_data):
                self._delete_from_pending(video_data["youtube_id"])
                record(self.task, "saved", item=video_data["youtube_id"])
                return 1, 0, 0
        result = self._download(video_data, observed)
        if result is None:
            return 0, 0, 0
        return (1, 0, 0) if result else (0, 0, 1)

    def run_followup(self, video_id):
        """Track this video separately from the rest of the run."""
        record(self.task, "manual", item=video_id)
        self.interrupted_id = video_id
        self.rotating = False
        request = self.task.request
        request.cv_skipped = request.cv_gone = False
        request.cv_failure = ""
        saved = self.run_one(video_id)
        self.interrupted_id = None
        return int(saved)

    def run_one(self, video_id):
        """One explicit request, independent of scheduled queue selection."""
        item, status = PendingInteract(video_id).get_item()
        if self.task.is_stopped():
            return False
        if (
            status == 404
            or item.get("status") != "pending"
            or item.get("youtube_id") != video_id
        ):
            self.task.request.cv_gone = True
            self.task.request.cv_skipped = True
            record(self.task, "gone", item=video_id)
            return False
        # A restart can land between the archive move and pending cleanup.
        archived = self.recovering and self._already_archived(item)
        if archived:
            self._delete_from_pending(video_id)
            record(self.task, "saved", item=video_id)
        elif not self._download(item, None, single=True):
            return False
        post = DownloadPostProcess(self.task)
        record(self.task, "comments")
        if archived:
            self.task.send_progress(["Already saved. Checking comments."])
        else:
            self._notify(item, "Checking comments", "comments")
        post.get_comments([video_id])
        post.embed_metadata([video_id])
        return True

    def _already_archived(self, item):
        """An index entry alone can predate an interrupted archive move."""
        vid, channel = item["youtube_id"], item["channel_id"]
        path = video_path(self.MEDIA_DIR, channel, vid)
        if not path.is_file():
            return False
        result, status = ElasticWrap(f"ta_video/_doc/{vid}").get()
        if status not in (200, 404):
            raise RuntimeError("Unable to verify the archived video")
        video = result.get("_source", {})
        return (
            status == 200
            and video.get("media_url") == f"{channel}/{vid}.mp4"
            and video.get("media_size") == path.stat().st_size > 0
        )

    def _download(self, video_data, observed, single=False):
        """Recheck before transfer, including retries and Download now."""
        cid = video_data["channel_id"]
        vid = video_data["youtube_id"]
        cap = admission.limits().get(cid)
        # Manual channel cleanup must also exclude uncapped transfers.
        with admission.lock("transfer-" + cid, wait=not cap) as acquired:
            reason = (
                admission.blocked(video_data, cap)
                if acquired
                else "Channel busy"
            )
            if not reason:
                return self._transfer(video_data, observed, single)
            print(f"{vid}: skipped, {reason}")
            stage = {
                admission.EXCLUDED: "excluded",
                admission.FULL: "full",
            }.get(reason, "capacity_unknown")
            record(self.task, stage, item=vid)
            if single:
                self.task.request.cv_skipped = True
            elif reason == admission.EXCLUDED:
                self.skipped_ids.add(vid)
            else:
                self.paused_channels.add(cid)
            return None

    def _transfer(self, video_data, observed, single):
        """Download, index and archive one video with history."""
        youtube_id = video_data["youtube_id"]
        channel_id = video_data["channel_id"]
        print(f"{youtube_id}: Downloading video")
        record(
            self.task, "fetch", item=youtube_id, media=video_data.get("title")
        )
        self.transfer_start = monotonic()
        self.transfer = {
            "steps": {},
            "video_id": youtube_id,
            "title": video_data.get("title") or "Untitled video",
            "channel": video_data.get("channel_name") or "",
            "single": single,
        }
        self.transferring = False
        self._notify(video_data, "Checking available formats", "prepare")

        scheduled.discard(youtube_id)
        if self.rotating or video_data.get("auto_start"):
            channel_order.started(
                channel_id if self.rotating else None, youtube_id
            )
        with Attempt(video_data, observed) as attempt:
            self.failure = "Download failed"
            success = self._dl_single_vid(youtube_id, channel_id)
            if not success:
                if single:
                    self.task.request.cv_failure = self.failure
                else:
                    # Search can lag a queue write. Never spin on a failed ID.
                    self.skipped_ids.add(youtube_id)
                attempt.finish(reason=self.failure)
                record(self.task, "miss", item=youtube_id, reason=self.failure)
                return False

            attempt.stage = "Indexing failed"
            record(self.task, "index", item=youtube_id)
            self._notify(video_data, "Indexing video metadata", "index")
            video_type = VideoTypeEnum(video_data["vid_type"])
            vid_dict = index_new_video(youtube_id, video_type=video_type)
            if not single:
                RedisQueue(self.CHANNEL_QUEUE).add(channel_id)
                RedisQueue(self.VIDEO_QUEUE).add(youtube_id)

            attempt.stage = "Archive move failed"
            record(self.task, "archive", item=youtube_id)
            self._notify(video_data, "Moving file to library", "archive")
            self.move_to_archive(vid_dict)
            attempt.finish(size=vid_dict.get("media_size"))
            record(self.task, "saved", item=youtube_id)
        self._notify(video_data, "Saved to library", "saved")
        self._delete_from_pending(youtube_id)
        if os.getenv("CV_PLEX_PUSH"):
            from playlist.src.plex_push import queue_push

            queue_push()
        return True

    def _window_closed(self, cid):
        return getattr(self, "has_windows", False) and cid in policies.blocked(
            policies.read_book()
        )

    def _post_process(self, downloaded, failed):
        if self.policy_start:
            if downloaded or failed:
                DownloadPostProcess(self.task).run(cleanup=False)
        else:
            DownloadPostProcess(self.task).run()

    def _activity(self, phase):
        """Keep first-seen step offsets for this video, even after reload."""
        steps = self.transfer["steps"]
        if phase not in steps:
            steps[phase] = int(monotonic() - self.transfer_start)
        return dict(self.transfer, phase=phase, steps=steps.copy())

    def _notify(self, video_data, message, phase):
        """send progress notification to task"""
        if not self.task:
            return

        typ = VideoTypeEnum(video_data["vid_type"]).value.rstrip("s").title()
        title = video_data.get("title")
        self.task.send_progress(
            [f"Processing {typ}: {title}", message],
            transfer=self._activity(phase),
        )

    def _get_next(self, auto_only):
        """get next item in queue"""
        must_list = [{"term": {"status": {"value": "pending"}}}]
        must_not_list = [{"exists": {"field": "message"}}]
        book = policies.read_book()
        gates = policies.windows(book)
        self.has_windows = bool(gates)
        closed = list(policies.blocked(book)) + sorted(
            getattr(self, "paused_channels", ())
        )
        if getattr(self, "skipped_ids", None):
            must_not_list.append({"ids": {"values": sorted(self.skipped_ids)}})
        if closed:
            must_not_list.append({"terms": {"channel_id": closed}})
        if self.policy_start:
            only = [
                cid
                for cid, gate in gates.items()
                if gate["start"] == self.policy_start
            ]
            if not only:
                return False
            must_list.append({"terms": {"channel_id": only}})
        if auto_only:
            must_list.append({"term": {"auto_start": {"value": True}}})

        query = {"bool": {"must": must_list, "must_not": must_not_list}}
        order = book.get("queue_order", policies.DEFAULT_QUEUE)
        self.rotating = order["enabled"]
        state = scheduled.read()
        self.order_revision = state["revision"]
        if self.resume_candidate:
            # Preserve the partial transfer only if it is still eligible.
            match = channel_order.pick(
                query, [{"ids": {"values": [self.resume_candidate]}}], []
            )
            if match:
                return match
            self.resume_candidate = None
        return scheduled.next_item(query, order, state)

    def _progress_hook(self, response):
        """process the progress_hooks from yt_dlp"""
        if not self.task:
            return
        finished = response.get("status") == "finished"
        if not self.transferring and not finished:
            record(self.task, "transfer", item=self.transfer["video_id"])
            self.transferring = True
        data = self._activity("processing" if finished else "transfer")
        for key, field in (
            ("downloaded", "downloaded_bytes"),
            ("total", "total_bytes"),
            ("speed", "speed"),
            ("eta", "eta"),
        ):
            value = response.get(field)
            if isinstance(value, (int, float)) and value >= 0:
                data[key] = value
        estimate = response.get("total_bytes_estimate")
        if (
            not data.get("total")
            and isinstance(estimate, (int, float))
            and estimate > 0
        ):
            data.update(total=estimate, estimated=True)
        progress = False
        if data.get("total") and "downloaded" in data:
            progress = min(1, data["downloaded"] / data["total"])
        # A finished stream can be followed by another audio/video stream.
        detail = "Processing stream" if finished else "Transferring media"
        if progress is not False:
            detail += f" · {progress:.1%}"
        self.task.send_progress(
            [self.transfer["title"], detail], progress=progress, transfer=data
        )

    def _build_obs(self):
        """collection to build all obs passed to yt-dlp"""
        self._build_obs_basic()
        self._build_obs_user()
        self._build_obs_postprocessors()

    def _build_obs_basic(self):
        """initial obs"""
        self.obs = {
            "merge_output_format": "mp4",
            "outtmpl": (self.CACHE_DIR + "/download/%(id)s.mp4"),
            "progress_hooks": [self._progress_hook],
            "noprogress": True,
            "continuedl": True,
            "writethumbnail": False,
            "noplaylist": True,
            "color": "no_color",
        }

    def _build_obs_user(self):
        """build user customized options"""
        if self.config["downloads"]["format"]:
            self.obs["format"] = self.config["downloads"]["format"]
        if self.config["downloads"]["format_sort"]:
            format_sort = self.config["downloads"]["format_sort"]
            format_sort_list = [i.strip() for i in format_sort.split(",")]
            self.obs["format_sort"] = format_sort_list
        if self.config["downloads"]["limit_speed"]:
            self.obs["ratelimit"] = (
                self.config["downloads"]["limit_speed"] * 1024
            )

        throttle = self.config["downloads"]["throttledratelimit"]
        if throttle:
            self.obs["throttledratelimit"] = throttle * 1024

    def _build_obs_postprocessors(self):
        """add postprocessor to obs"""
        postprocessors = []

        if self.config["downloads"]["add_metadata"]:
            # full metadata is added in DownloadPostProcess
            postprocessors.append(
                {
                    "key": "FFmpegMetadata",
                    "add_chapters": True,
                }
            )

        self.obs["postprocessors"] = postprocessors

    def _set_overwrites(self, obs: dict, channel_id: str) -> None:
        """add overwrites to obs"""
        rules = policies.effective(policies.read_book(), channel_id)
        if rules["format"]:
            obs["format"] = rules["format"]
            return
        overwrites = self.channel_overwrites.get(channel_id)
        if overwrites and overwrites.get("download_format"):
            obs["format"] = overwrites.get("download_format")

    def _dl_single_vid(self, youtube_id: str, channel_id: str) -> bool:
        """download single video"""
        obs = self.obs.copy()
        self._set_overwrites(obs, channel_id)
        dl_cache = os.path.join(self.CACHE_DIR, "download")

        success, message = YtWrap(obs, self.config).download(youtube_id)
        if not success:
            self.failure = failure_reason(message)
            self._handle_error(youtube_id, message, self.failure)

        if self.obs["writethumbnail"]:
            # webp files don't get cleaned up automatically
            all_cached = ignore_filelist(os.listdir(dl_cache))
            to_clean = [i for i in all_cached if not i.endswith(".mp4")]
            for file_name in to_clean:
                file_path = os.path.join(dl_cache, file_name)
                os.remove(file_path)

        return success

    @staticmethod
    def _handle_error(youtube_id, message, reason):
        """Hold access failures for an explicit retry after access changes."""
        doc = {"message": message}
        path = f"ta_download/_update/{youtube_id}"
        if reason in ("Private video", "Membership required"):
            doc = {"message": reason, "auto_start": False}
            path += "?refresh=wait_for"
        ElasticWrap(path).post(data={"doc": doc})

    def move_to_archive(self, vid_dict):
        """move downloaded video from cache to archive"""
        video_id = vid_dict["youtube_id"]
        target = indexed_video(self.MEDIA_DIR, vid_dict, video_id)
        source = child_path(self.CACHE_DIR, "download", target.name)
        archive_file(source, target)

    @staticmethod
    def _delete_from_pending(youtube_id):
        """delete downloaded video from pending index if its there"""
        path = f"ta_download/_doc/{youtube_id}?refresh=true"
        _, _ = ElasticWrap(path).delete()

    def _reset_auto(self):
        """reset autostart to defaults after queue stop"""
        if self.policy_start:
            return
        path = "ta_download/_update_by_query"
        query = {"term": {"auto_start": {"value": True}}}
        closed = policies.blocked(policies.read_book())
        if closed:
            query = {
                "bool": {
                    "must": [query],
                    "must_not": [{"terms": {"channel_id": closed}}],
                }
            }
        data = {
            "query": query,
            "script": {
                "source": "ctx._source.auto_start = false",
                "lang": "painless",
            },
        }
        response, _ = ElasticWrap(path).post(data=data)
        updated = response.get("updated")
        if updated:
            print(f"[download] reset auto start on {updated} videos.")


class DownloadPostProcess(DownloaderBase):
    """handle task to run after download queue finishes"""

    def run(self, cleanup=True):
        """Extra channel wakeups must not trigger library-wide deletions."""
        if cleanup:
            record(self.task, "cleanup")
            self.auto_delete_all()
            self.auto_delete_overwrites()
        record(self.task, "playlists")
        self.refresh_playlist()
        record(self.task, "matching")
        self.match_videos()
        record(self.task, "comments")
        self.get_comments()
        self.embed_metadata()

        RedisQueue(self.VIDEO_QUEUE).clear()

    def auto_delete_all(self):
        """handle auto delete"""
        autodelete_days = self.config["downloads"]["autodelete_days"]
        if not autodelete_days:
            return

        print(f"auto delete older than {autodelete_days} days")
        now_lte = str(self.now - autodelete_days * 24 * 60 * 60)
        channel_overwrite = "channel.channel_overwrites.autodelete_days"
        data = {
            "query": {
                "bool": {
                    "must": [
                        {"range": {"player.watched_date": {"lte": now_lte}}},
                        {"term": {"player.watched": True}},
                    ],
                    "must_not": [
                        {"exists": {"field": channel_overwrite}},
                    ],
                }
            },
            "sort": [{"player.watched_date": {"order": "asc"}}],
        }
        self._auto_delete_watched(data)

    def auto_delete_overwrites(self):
        """handle per channel auto delete from overwrites"""
        for channel_id, value in self.channel_overwrites.items():
            if "autodelete_days" in value:
                autodelete_days = value.get("autodelete_days")
                if autodelete_days is None:
                    continue

                print(f"{channel_id}: delete older than {autodelete_days}d")
                now_lte = str(self.now - autodelete_days * 24 * 60 * 60)
                must_list = [
                    {"range": {"player.watched_date": {"lte": now_lte}}},
                    {"term": {"channel.channel_id": {"value": channel_id}}},
                    {"term": {"player.watched": True}},
                ]
                data = {
                    "query": {"bool": {"must": must_list}},
                    "sort": [{"player.watched_date": {"order": "desc"}}],
                }
                self._auto_delete_watched(data)

    @staticmethod
    def _auto_delete_watched(data) -> None:
        """delete watched videos after x days"""
        to_delete = IndexPaginate("ta_video", data).get_results()
        if not to_delete:
            return

        removed = []
        for video in to_delete:
            # Recheck protection before each removal.
            cid = (video.get("channel") or {}).get("channel_id")
            if not cid or policies.archived(policies.read_book(), cid):
                continue
            youtube_id = video["youtube_id"]
            print(f"{youtube_id}: auto delete video")
            YoutubeVideo(youtube_id).delete_media_file()
            removed.append(video)

        if not removed:
            return

        print("add deleted to ignore list")

        parsed_ids: list[ParsedURLType] = []

        for video_item in removed:
            vid_type = getattr(VideoTypeEnum, video_item["vid_type"].upper())
            parsed_ids.append(
                {
                    "type": "video",
                    "url": video_item["youtube_id"],
                    "vid_type": vid_type,
                }
            )

        PendingList(youtube_ids=parsed_ids).parse_url_list(status="ignore")

    def refresh_playlist(self) -> None:
        """match videos with playlists"""
        self.add_playlists_to_refresh()

        queue = RedisQueue(self.PLAYLIST_QUEUE)
        while True:
            total = queue.max_score()
            playlist_id, idx = queue.get_next()
            if not playlist_id or not idx or not total:
                break

            try:
                playlist = YoutubePlaylist(playlist_id)
                playlist.update_playlist(skip_on_empty=True)
                if not playlist.json_data:
                    raise ValueError("no json data extracted for playlist")

            except (ValueError, RuntimeError, OSError) as err:
                message = [
                    f"{playlist_id}: skip failed playlist import",
                    type(err).__name__,
                ]
                print(message)
                if self.task:
                    self.task.send_progress(message)

                continue

            if not self.task:
                continue

            channel_name = playlist.json_data["playlist_channel"]
            playlist_title = playlist.json_data["playlist_name"]
            message = [
                f"Post Processing Playlists for: {channel_name}",
                f"{playlist_title} [{idx}/{total}]",
            ]
            progress = idx / total
            self.task.send_progress(message, progress=progress)
            rand_sleep(self.config)

    def add_playlists_to_refresh(self) -> None:
        """add playlists to refresh"""
        if self.task:
            message = ["Post Processing Playlists", "Scanning for Playlists"]
            self.task.send_progress(message)

        playlists = get_playlists(subscribed_only=True, source=["playlist_id"])
        subscribed = [row["playlist_id"] for row in playlists]
        queue = RedisQueue(self.PLAYLIST_QUEUE)
        queue.add_list(due_ids(subscribed, self.config))
        seen = set(subscribed)
        # Persist each channel before fetching the next one.
        for group in self._channel_playlists():
            ids = [pid for pid in group if pid not in seen]
            if ids:
                queue.add_list(due_ids(ids, self.config))
                seen.update(ids)
        # Keep matching new downloads against cached playlists.
        self._add_video_playlists()

    def _channel_playlists(self):
        """Discover new IDs even when existing lists are still fresh."""
        queue = RedisQueue(self.CHANNEL_QUEUE)
        while True:
            channel_id, _ = queue.get_next()
            if not channel_id:
                break

            channel = YoutubeChannel(channel_id)
            channel.get_from_es()
            if not channel.json_data:
                print(f"{channel_id}: skip failed channel import")
                continue

            overwrites = channel.get_overwrites()
            if overwrites.get("index_playlists"):
                channel.get_all_playlists()
                yield [item[0] for item in channel.all_playlists]

    def _add_video_playlists(self):
        """add other playlists for quick sync"""
        all_playlists = RedisQueue(self.PLAYLIST_QUEUE).get_all()
        must_not = [{"terms": {"playlist_id": all_playlists}}]
        video_ids = RedisQueue(self.VIDEO_QUEUE).get_all()
        must = [{"terms": {"playlist_entries.youtube_id": video_ids}}]
        data = {
            "query": {"bool": {"must_not": must_not, "must": must}},
            "_source": ["playlist_id"],
        }
        playlists = IndexPaginate("ta_playlist", data).get_results()
        to_add = [i["playlist_id"] for i in playlists]
        RedisQueue(self.PLAYLIST_QUICK).add_list(to_add)

    def match_videos(self) -> None:
        """scan rest of indexed playlists to match videos"""
        queue = RedisQueue(self.PLAYLIST_QUICK)
        while True:
            total = queue.max_score()
            playlist_id, idx = queue.get_next()
            if not playlist_id or not idx or not total:
                break

            playlist = YoutubePlaylist(playlist_id)
            playlist.get_from_es()
            if not playlist.json_data:
                print(f"{playlist_id}: skip failed playlist import")
                continue

            playlist.match_local()

            if not self.task:
                continue

            message = [
                "Post Processing Playlists.",
                f"Validate Playlists: - {idx}/{total}",
            ]
            progress = idx / total
            self.task.send_progress(message, progress=progress)

    def get_comments(self, video_ids=None):
        """get comments from youtube"""
        if video_ids is None:
            video_ids = RedisQueue(self.VIDEO_QUEUE).get_all()
        comment_list = CommentList(task=self.task)
        comment_list.add(video_ids=video_ids)
        comment_list.index()

    def embed_metadata(self, video_ids=None):
        """embed metadata in media file"""
        if not self.config["downloads"].get("add_metadata"):
            return

        if video_ids is None:
            video_ids = RedisQueue(self.VIDEO_QUEUE).get_all()
        total = len(video_ids)
        for idx, youtube_id in enumerate(video_ids, start=1):
            record(
                self.task,
                "embedding",
                item=youtube_id,
                current=idx,
                total=total,
            )
            YoutubeVideo(youtube_id).embed_metadata()
            record(
                self.task, "embed", item=youtube_id, current=idx, total=total
            )

            if not self.task:
                continue

            message = [
                "Post Processing Videos.",
                f"Embed metadata: - {idx}/{total}",
            ]
            progress = idx / total
            self.task.send_progress(message, progress=progress)
