"""
Functionality:
- handle download queue
- linked with ta_dowload index
"""

import json
from datetime import datetime
from functools import partial
from zoneinfo import ZoneInfo

from appsettings.src.config import AppConfig
from channel.src import admission, policies
from channel.src.index import YoutubeChannel
from channel.src.remote_query import (
    ChannelRemoved,
    ScanUnavailable,
    get_last_channel_videos,
    suspend_removed,
)
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap, IndexPaginate
from common.src.helper import (
    get_channels,
    get_duration_str,
    is_shorts,
    rand_sleep,
)
from common.src.urlparser import ParsedURLType
from download.serializers import DownloadItemSerializer
from download.src import scan_pacing
from download.src.queue_interact import PendingInteract
from download.src.thumbnails import ThumbManager
from playlist.src.index import YoutubePlaylist
from task.src.job_log import record
from video.src.constants import VideoTypeEnum
from video.src.index import YoutubeVideo


class PendingIndex:
    """base class holding all export methods"""

    def __init__(self):
        self.all_pending = False
        self.all_ignored = False
        self.all_videos = False
        self.all_channels = False
        self.channel_overwrites = False
        self.video_overwrites = False
        self.to_skip: set[str] = set()

    def get_download(self):
        """get a list of all pending videos in ta_download"""
        data = {
            "query": {"match_all": {}},
            "sort": [{"timestamp": {"order": "asc"}}],
        }
        all_results = IndexPaginate("ta_download", data).get_results()

        self.all_pending = []
        self.all_ignored = []
        self.pending_ids = set()
        self.to_skip.clear()

        for result in all_results:
            self.to_skip.add(result["youtube_id"])
            if result["status"] == "pending":
                self.all_pending.append(result)
                self.pending_ids.add(result["youtube_id"])
            elif result["status"] == "ignore":
                self.all_ignored.append(result)

    def get_indexed(self):
        """get a list of all videos indexed"""
        data = {
            "query": {"match_all": {}},
            "sort": [{"published": {"order": "desc"}}],
        }
        self.all_videos = IndexPaginate("ta_video", data).get_results()
        for video in self.all_videos:
            self.to_skip.add(video["youtube_id"])

    def get_channels(self):
        """get a list of all channels indexed"""
        self.all_channels = []
        self.channel_overwrites = {}
        channels = get_channels(subscribed_only=False)

        for channel in channels:
            channel_id = channel["channel_id"]
            self.all_channels.append(channel_id)
            if channel.get("channel_overwrites"):
                self.channel_overwrites.update(
                    {channel_id: channel.get("channel_overwrites")}
                )

        self._map_overwrites()

    def _map_overwrites(self):
        """map video ids to channel ids overwrites"""
        self.video_overwrites = {}
        for video in self.all_pending:
            video_id = video["youtube_id"]
            channel_id = video["channel_id"]
            overwrites = self.channel_overwrites.get(channel_id, False)
            if overwrites:
                self.video_overwrites.update({video_id: overwrites})


class PendingList(PendingIndex):
    """manage the pending videos list"""

    yt_obs = {
        "noplaylist": True,
        "writethumbnail": True,
        "simulate": True,
        "check_formats": None,
    }

    def __init__(
        self,
        youtube_ids: list[ParsedURLType],
        task=None,
        auto_start=False,
        flat=False,
        force=False,
    ):
        super().__init__()
        self.config = AppConfig().config
        self.youtube_ids = youtube_ids
        self.task = task
        self.auto_start = auto_start
        self.flat = flat
        self.force = force
        self.missing_videos: list[dict] = []
        self.added = 0
        self._access_book = None
        self.channel_scan = False
        self.scan_progress = None
        self.excluded = set()

    def parse_url_list(self, status="pending") -> int:
        """extract youtube ids from list"""
        self.added = 0
        self._access_book = None
        self.get_download()
        # Re-download can replace a library copy, never a live queue row.
        self.queued_ids = self.to_skip.copy()
        self.get_indexed()
        self.get_channels()
        self.excluded = admission.excluded_ids()
        self.to_skip.update(self.excluded)
        if self.channel_scan:
            self._group_policies()
        known = self._known_items() if self.task else {}
        total = len(self.youtube_ids)
        self.suspended_channels = set()
        entries = self._remaining_entries()
        for idx, entry, key in entries:
            before = self.added
            if self.task:
                self.task.send_progress(
                    message_lines=[f"Extracting URL {idx}/{total}"],
                    progress=idx / total,
                )

            record(
                self.task,
                "scan",
                item=entry.get("url"),
                tab=self._scan_tab(entry),
                current=idx,
                total=total,
            )
            try:
                self._process_entry(entry, idx, total)
            except ChannelRemoved:
                if not self.channel_scan or entry["type"] != "channel":
                    raise
                cid = entry["url"]
                suspend_removed(cid)
                self.suspended_channels.add(cid)
                record(
                    self.task,
                    "channel_removed",
                    item=cid,
                    current=idx,
                    total=total,
                )
                continue
            self._queue_result(entry, status, known, idx, total)

            if self.task and self.task.is_stopped():
                break

            if self.scan_progress:
                self.scan_progress.save(key, self.added - before)

            pacing = partial(
                record, self.task, "pacing", current=idx, total=total
            )
            if not scan_pacing.active.get():
                rand_sleep(self.config, before_sleep=pacing)

        return self.added

    def _scan_tab(self, entry):
        """Label repeated sources without exposing arbitrary input."""
        if entry["type"] == "playlist":
            return "playlist"
        if entry["type"] != "channel":
            return ""
        if self.channel_scan and entry["url"] in getattr(
            self, "policy_groups", {}
        ):
            return "policy"
        return str(entry.get("vid_type", ""))

    def _remaining_entries(self):
        """Identify tabs after policy grouping, independent of list order."""
        for idx, entry in enumerate(self.youtube_ids, start=1):
            if (
                entry["type"] == "channel"
                and entry["url"] in self.suspended_channels
            ):
                continue
            key = None
            if self.scan_progress:
                key = f"{entry['type']}:{entry['url']}:{entry['vid_type']}"
                if key in self.scan_progress.done:
                    continue
                self.scan_progress.check()
            yield idx, entry, key

    def _known_items(self):
        """Reuse the catalog already loaded for this scan."""
        requested = {
            e["url"] for e in self.youtube_ids if e["type"] == "video"
        }
        if not requested:
            return {}
        return {
            row["youtube_id"]: (state, row.get("title", ""))
            for state, rows in (
                ("ignored", self.all_ignored),
                ("pending", self.all_pending),
                ("library", self.all_videos),
            )
            for row in rows
            if row["youtube_id"] in requested
        }

    def _queue_result(self, entry, status, known, idx, total):
        item = entry.get("url")
        outcome, media = known.get(item, ("empty", ""))
        if item in getattr(self, "excluded", ()):
            outcome = "excluded"
        if outcome == "pending" and self.auto_start:
            outcome = "priority"
        count = 0
        if self.missing_videos:
            if entry["type"] == "video":
                media = self.missing_videos[0].get("title", "")
            written = self._admit(status)
            count = len(written)
            self._remember_writes(written, status, known)
            outcome = "added" if status == "pending" else "ignore"
            if not count:
                outcome = self.skipped_reason or "unknown"
            self.added += count
            self.missing_videos = []
        record(
            self.task,
            "scanned",
            item=item,
            current=idx,
            total=total,
            outcome=outcome,
            media=media,
            count=count,
        )

    def _remember_writes(self, written, status, known):
        """Do not overwrite earlier successes when input lists overlap."""
        self.to_skip.update(written)
        self.queued_ids.update(written)
        if self.task:
            state = "pending" if status == "pending" else "ignored"
            for row in self.missing_videos:
                if row["youtube_id"] in written:
                    known[row["youtube_id"]] = (state, row["title"])

    def _group_policies(self):
        """Merge enabled tabs before counting the newest matches."""
        from channel.src.policies import assigned, scan_rules
        from channel.src.selection import catalog

        book = policies.read_book()
        self._access_book = book
        self.policy_groups = {}
        jobs = []
        for entry in self.youtube_ids:
            cid = entry["url"]
            if not assigned(book, cid):
                jobs.append(entry)
                continue
            rules = scan_rules(book, cid)
            if rules["schedule"]["mode"] == "manual":
                record(self.task, "manual_only", item=cid)
                continue
            if cid not in self.policy_groups:
                jobs.append(entry)
                self.policy_groups[cid] = (rules, [])
            self.policy_groups[cid][1].append(
                (entry["vid_type"], entry["limit"])
            )
        self.youtube_ids = jobs
        if self.policy_groups:
            self.catalog = catalog(
                self.all_videos,
                self.all_pending,
                self.all_ignored,
                getattr(self, "excluded", set()),
            )

    def _process_entry(self, entry: ParsedURLType, idx: int, total: int):
        """process single entry from url list"""
        if entry["type"] == "video":
            to_add = self._add_video(entry["url"], entry["vid_type"])
            expected = entry.get("expected_channel")
            if to_add and expected and expected != to_add["channel_id"]:
                self.missing_videos.remove(to_add)
                return
            if to_add:
                self._notify_add(
                    item_type="video",
                    name=to_add["title"],
                    idx=idx,
                    total=total,
                )

        elif entry["type"] == "channel":
            if self.channel_scan and entry["url"] in self.policy_groups:
                self._policy_channel(entry["url"])
            else:
                self._parse_channel(entry)
        elif entry["type"] == "playlist":
            self._parse_playlist(entry["url"], entry.get("limit"))
        else:
            raise ValueError(f"invalid url_type: {entry}")

    def _add_video(self, url, vid_type) -> dict | None:
        """add video to list"""
        if url in self.excluded:
            return None
        if self.auto_start and url in self.pending_ids:
            PendingInteract(youtube_id=url, status="priority").update_status()
            return None

        if url in self.queued_ids or (not self.force and url in self.to_skip):
            return None

        to_add = self._parse_video(url, vid_type)
        if to_add:
            self.missing_videos.append(to_add)

        return to_add

    def _yield_source(self, current=None, total=None):
        """Finish the current metadata request before a cooperative pause."""
        if current and (pacer := scan_pacing.active.get()):
            pacer.report(current, total, self.flat)
        return bool(self.scan_progress and self.scan_progress.yielding())

    def _policy_channel(self, cid):
        from channel.src.selection import discover

        rules, queries = self.policy_groups[cid]
        try:
            results, report = discover(
                cid,
                queries,
                self.config,
                rules,
                self.catalog,
                lambda: self._yield_source()
                or bool(self.task and self.task.is_stopped()),
            )
        except ChannelRemoved:
            raise
        except ScanUnavailable as exc:
            record(self.task, "scan_failed", item=cid)
            print(f"{cid}: skipping incomplete channel scan. {exc}")
            return
        print(f"{cid}: policy chose {len(results)} of {len(report)}")
        if not results:
            return
        handler = YoutubeChannel(cid)
        handler.build_json(upload=False)
        if not handler.json_data:
            return
        for idx, item in enumerate(results, 1):
            if self._yield_source(idx, len(results)) or (
                self.task and self.task.is_stopped()
            ):
                return
            value = self._parse_channel_video(
                item, VideoTypeEnum(item["vid_type"]), handler.json_data
            )
            if value and value["channel_id"] == cid:
                self.missing_videos.append(value)
                self._notify_add(
                    "channel",
                    handler.json_data["channel_name"],
                    idx,
                    len(results),
                )

    def _parse_channel(self, entry) -> None:
        """parse channel"""
        url = entry["url"]
        vid_type = VideoTypeEnum(str(entry["vid_type"]).lower())
        limit = entry.get("limit")

        try:
            video_results = get_last_channel_videos(
                channel_id=url,
                config=self.config,
                limit=limit,
                query_filter=vid_type,
                require_response=self.channel_scan,
            )
        except ChannelRemoved:
            raise
        except ScanUnavailable:
            record(self.task, "scan_failed", item=url)
            return
        if not video_results:
            print(f"{url}: no videos to add from channel, skipping")
            return

        channel_handler = YoutubeChannel(url)
        channel_handler.build_json(upload=False)
        if not channel_handler.json_data:
            record(self.task, "issue", item=url)
            print(f"{url}: channel metadata extraction failed, skipping")
            return

        total = len(video_results)
        for idx, video_data in enumerate(video_results, start=1):
            if self._yield_source(idx, total):
                break
            to_add = self._parse_channel_video(
                video_data, vid_type, channel_handler.json_data
            )
            if self.task and self.task.is_stopped():
                break

            if not to_add:
                continue

            self.missing_videos.append(to_add)
            self._notify_add(
                item_type="channel",
                name=channel_handler.json_data["channel_name"],
                idx=idx,
                total=total,
            )

    def _restricted(self, item, fallback=None):
        """Apply uploader access policy to discovery, never a direct retry."""
        access = item.get("availability")
        if access == "private":
            return True
        if not access and item.get("title") == "[Private video]":
            return not item.get("channel_id")
        if access not in ("subscriber_only", "premium_only"):
            return False
        uploader = item.get("channel_id") or fallback
        if not uploader:
            return True
        if self._access_book is None:
            self._access_book = policies.read_book()
        return not policies.effective(self._access_book, uploader)["members"]

    def _parse_channel_video(
        self, video_data, vid_type, channel_json
    ) -> dict | None:
        """parse video of channel"""
        video_id = video_data["id"]
        if video_id in self.to_skip or self._restricted(
            video_data, channel_json["channel_id"]
        ):
            return None

        # fallback
        channel_name = channel_json["channel_name"]
        channel_id = channel_json["channel_id"]

        if self.flat:
            if not video_data.get("channel"):
                video_data["channel"] = channel_name

            if not video_data.get("channel_id"):
                video_data["channel_id"] = channel_id

            to_add = self._parse_entry(
                youtube_id=video_id,
                video_data=video_data,
            )
        else:
            to_add = self._parse_video(video_id, vid_type, discovery=True)

        return to_add

    def _parse_playlist(self, url: str, limit: int | None):
        """fast parse playlist"""
        playlist = YoutubePlaylist(url)
        playlist.update_playlist()
        if not playlist.youtube_meta:
            record(self.task, "issue", item=url)
            print(f"{url}: playlist metadata extraction failed, skipping")
            return

        video_results = playlist.youtube_meta["entries"]
        if limit:
            video_results = video_results[:limit]

        total = len(video_results)
        for idx, video_data in enumerate(video_results, start=1):
            if self._yield_source(idx, total):
                break
            video_id = video_data["id"]
            if self.task and self.task.is_stopped():
                break
            if video_id in self.to_skip or self._restricted(video_data):
                continue

            # A playlist owner is not necessarily the video's uploader.
            if self.flat and video_data.get("channel_id"):
                if not video_data.get("channel"):
                    video_data["channel"] = playlist.youtube_meta["channel"]

                to_add = self._parse_entry(video_id, video_data)
            else:
                to_add = self._parse_video(
                    video_id, vid_type=None, discovery=True
                )

            if not to_add:
                continue

            self.missing_videos.append(to_add)
            self._notify_add(
                item_type="playlist",
                name=playlist.json_data["playlist_name"],
                idx=idx,
                total=total,
            )

    def _parse_video(
        self, url: str, vid_type, *, discovery=False
    ) -> dict | None:
        """parse video when not flat, fetch from YT"""
        video = YoutubeVideo(youtube_id=url)
        video.get_from_youtube()

        if not video.youtube_meta:
            record(self.task, "issue", item=url)
            print(f"{url}: video metadata extraction failed, skipping")
            if self.task:
                self.task.send_progress(
                    message_lines=[
                        "Video extraction failed.",
                        f"{video.error}",
                    ],
                    level="error",
                )
            return None

        expected_keys = {"id", "title", "channel", "channel_id"}
        if not set(video.youtube_meta.keys()).issuperset(expected_keys):
            record(self.task, "issue", item=url)
            print(f"{url}: video metadata extraction incomplete, skipping")
            if self.task:
                self.task.send_progress(
                    message_lines=[
                        "Video extraction failed.",
                        "Metadata extraction incomplete.",
                    ],
                    level="error",
                )
            return None

        if discovery and self._restricted(video.youtube_meta):
            return None

        video.youtube_meta["vid_type"] = vid_type
        to_add = self._parse_entry(
            youtube_id=url,
            video_data=video.youtube_meta,
        )
        if not to_add:
            return None

        ThumbManager(item_id=url).download_video_thumb(to_add["vid_thumb_url"])
        if not scan_pacing.active.get():
            rand_sleep(self.config)

        return to_add

    def _parse_entry(
        self,
        youtube_id: str,
        video_data: dict,
    ) -> dict | None:
        """parse entry"""
        if video_data.get("id") != youtube_id:
            # skip premium videos with different id or redirects
            print(f"{youtube_id}: skipping redirect, id not matching")
            return None

        if video_data.get("live_status") in ["is_upcoming", "is_live"]:
            print(f"{youtube_id}: skip is_upcoming or is_live")
            return None

        to_add = {
            "channel_id": video_data["channel_id"],
            "channel_indexed": video_data["channel_id"] in self.all_channels,
            "channel_name": video_data["channel"],
            "duration": get_duration_str(video_data.get("duration", 0)),
            "published": self._extract_published(video_data),
            "timestamp": int(datetime.now().timestamp()),
            "title": video_data["title"],
            "vid_thumb_url": self._extract_thumb(video_data),
            "vid_type": self._extract_vid_type(video_data),
            "youtube_id": video_data["id"],
        }
        serializer = DownloadItemSerializer(data=to_add)
        is_valid = serializer.is_valid()
        if not is_valid:
            print(f"{youtube_id}: serializer failed: {serializer.errors}")
            self._notify_fail(403, youtube_id)
            return None

        return to_add

    def _extract_thumb(self, video_data) -> str | None:
        """extract thumb"""
        if "thumbnail" in video_data:
            return video_data["thumbnail"]

        if video_data.get("thumbnails"):
            return video_data["thumbnails"][-1]["url"]

        return None

    @staticmethod
    def _extract_published(video_data) -> int | None:
        """build published date or timestamp"""
        timestamp = video_data.get("timestamp")
        if timestamp and isinstance(timestamp, int):
            return timestamp

        if timestamp and isinstance(timestamp, float):
            return int(timestamp)

        if timestamp and isinstance(timestamp, str):
            try:
                # scientific string
                return int(float(timestamp))
            except (TypeError, ValueError):
                pass

        upload_date = video_data.get("upload_date")
        if upload_date:
            try:
                upload_date_time = datetime.strptime(upload_date, "%Y%m%d")
            except ValueError:
                youtube_id = video_data["id"]
                print(f"{youtube_id}: published date extraction failed.")
                return None

            tz = ZoneInfo(EnvironmentSettings.TZ)
            timestamp = int(upload_date_time.replace(tzinfo=tz).timestamp())
            return timestamp

        return None

    def _extract_vid_type(self, video_data) -> str:
        """build vid type"""
        if (
            "vid_type" in video_data
            and video_data["vid_type"]
            and str(video_data["vid_type"]) in VideoTypeEnum.values_known()
        ):
            return VideoTypeEnum(video_data["vid_type"]).value

        if video_data.get("live_status") == "was_live":
            return VideoTypeEnum.STREAMS.value

        if video_data.get("width", 0) > video_data.get("height", 0):
            return VideoTypeEnum.VIDEOS.value

        duration = video_data.get("duration")
        if duration and isinstance(duration, int):
            if duration > 3 * 60:
                return VideoTypeEnum.VIDEOS.value

        if is_shorts(video_data["id"]):
            return VideoTypeEnum.SHORTS.value

        return VideoTypeEnum.VIDEOS.value

    def add_to_pending(self, status="pending") -> int:
        """add missing videos to pending list"""

        return len(self._admit(status))

    def _admit(self, status) -> set[str]:
        """Return only confirmed IDs so a later input can retry failures."""
        self.skipped_reason = ""
        if status == "pending":
            with admission.admit(self.missing_videos) as (rows, capped):
                if not rows and self.missing_videos:
                    self.skipped_reason = "limited" if capped else "excluded"
                return self._write_pending(rows, status, capped)
        # Ignored items bypass admission, which normally removes duplicates.
        unique = {row["youtube_id"]: row for row in self.missing_videos}
        return self._write_pending(unique.values(), status, False)

    def _write_pending(self, rows, status, capped):
        total = len(rows)
        if not rows:
            self._notify_empty()
            return set()

        self._notify_start(total)
        bulk_list = []
        for video_entry in rows:
            video_entry.update(
                {
                    "status": status,
                    "auto_start": self.auto_start,
                }
            )
            video_id = video_entry["youtube_id"]
            action = {"index": {"_index": "ta_download", "_id": video_id}}
            bulk_list.append(json.dumps(action))
            bulk_list.append(json.dumps(video_entry))

        # add last newline
        bulk_list.append("\n")
        query_str = "\n".join(bulk_list)
        path = "_bulk?refresh=true" if capped else "_bulk"
        response, status_code = ElasticWrap(path).post(query_str, ndjson=True)
        if status_code not in [200, 201]:
            print(response)
            self._notify_fail(status_code)
            return set()
        ids = {row["youtube_id"] for row in rows}
        if not response.get("errors"):
            self._notify_done(total)
            return ids

        written = {
            result["_id"]
            for item in response.get("items", [])
            if (result := item.get("index"))
            and 200 <= result.get("status", 0) < 300
            and "error" not in result
        }
        self._notify_fail(status_code, ",".join(sorted(ids - written)))
        return ids & written

    def _notify_add(
        self, item_type: str, name: str, idx: int, total: int
    ) -> None:
        """notify"""
        if not self.task:
            return

        if self.flat:
            lines = [
                f"Bulk extracting {item_type.title()}: '{name}'.",
                f"Fast adding item {idx}/{total}.",
            ]
        else:
            lines = [
                f"Full extracting {item_type.title()}: '{name}'",
                f"Parsing item {idx}/{total}.",
            ]

        self.task.send_progress(
            message_lines=lines,
            progress=idx / total,
        )

    def _notify_empty(self):
        """notify nothing to add"""
        if not self.task:
            return

        self.task.send_progress(
            message_lines=[
                "Extracting videos completed.",
                "No new videos found to add.",
            ]
        )

    def _notify_start(self, total):
        """send notification for adding videos to download queue"""
        if not self.task:
            return

        self.task.send_progress(
            message_lines=[
                "Adding new videos to download queue.",
                f"Bulk adding {total} videos",
            ]
        )

    def _notify_done(self, total):
        """send done notification"""
        if not self.task:
            return

        self.task.send_progress(
            message_lines=[
                "Adding new videos to the queue completed.",
                f"Added {total} videos.",
            ]
        )

    def _notify_fail(self, status_code, failed_video_ids=None):
        """failed to add"""
        if not self.task:
            return

        record(self.task, "queue_error")
        message_lines = [
            "Adding extracted videos failed.",
            f"Status code: {status_code}",
        ]

        if failed_video_ids:
            message_lines.append(f"Failed Videos: {failed_video_ids}")

        self.task.send_progress(
            message_lines=message_lines,
            level="error",
        )
