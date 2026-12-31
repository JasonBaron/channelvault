"""
functionality:
- get metadata from youtube for a channel
- index and update in es
"""

from datetime import datetime

from channel.src import public_metadata
from channel.src.admission import remove_media
from channel.src.remote_query import get_last_channel_videos
from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap, IndexPaginate
from common.src.file_paths import child_path, media_id
from common.src.helper import rand_sleep
from common.src.index_generic import YouTubeItem
from download.src.thumbnails import ThumbManager
from download.src.yt_dlp_base import YtWrap
from playlist.src import discovery, refresh
from video.src.constants import VideoTypeEnum


class YoutubeChannel(YouTubeItem):
    """represents a single youtube channel"""

    es_path = False
    index_name = "ta_channel"
    yt_base = "https://www.youtube.com/channel/"
    yt_obs = {
        "playlist_items": "0,0",
        "skip_download": True,
    }

    def __init__(self, youtube_id, task=False):
        super().__init__(youtube_id)
        self.all_playlists = False
        self.observation = None
        self.header = {}
        self.task = task

    def get_from_youtube(self, obs_overwrite=None):
        super().get_from_youtube(obs_overwrite)
        if self.youtube_meta:
            self.header = public_metadata.fetch_header(self.youtube_id)

    def upload_to_es(self):
        super().upload_to_es()
        if self.observation:
            public_metadata.save(self.observation)
            self.observation = None

    def build_json(self, upload=False, fallback=False):
        """get from es or from youtube"""
        self.get_from_es()
        if self.json_data:
            return

        try:
            self.get_from_youtube()
        except Exception:  # pylint: disable=broad-except
            if not fallback:
                # only raise if we don't have fallback
                raise

        if not self.youtube_meta and fallback:
            self._video_fallback(fallback)
        else:
            if not self.youtube_meta:
                message = f"{self.youtube_id}: Failed to get metadata"
                raise ValueError(message)

            self.process_youtube_meta()
            self.get_channel_art()

        if upload:
            self.upload_to_es()

    def process_youtube_meta(self):
        """extract relevant fields"""
        tabs = self.get_channel_tabs()
        self.observation = public_metadata.observe(
            self.youtube_id,
            self.json_data,
            self.youtube_meta.get("channel_follower_count"),
            self.header,
            int(datetime.now().timestamp()),
        )
        self.youtube_meta["thumbnails"].reverse()
        channel_name = self.youtube_meta["uploader"] or self.youtube_meta["id"]
        description = self.youtube_meta.get("description") or None
        self.json_data = {
            "channel_active": True,
            "channel_description": description,
            "channel_id": self.youtube_id,
            "channel_last_refresh": self.observation["refresh"],
            "channel_name": channel_name,
            "channel_subs": self.observation["count"],
            "channel_subscribed": False,
            "channel_tags": self.youtube_meta.get("tags", []),
            "channel_tabs": tabs,
        }

        self._get_thumb_art()
        self._get_tv_art()
        self._get_banner_art()

    def _get_thumb_art(self) -> None:
        """extract thumb art"""
        for i in self.youtube_meta["thumbnails"]:
            if not i.get("width"):
                continue
            if i.get("width") == i.get("height"):
                self.json_data["channel_thumb_url"] = i["url"]
                return

    def _get_tv_art(self) -> None:
        """extract tv artwork"""
        for i in self.youtube_meta["thumbnails"]:
            if i.get("id") == "banner_uncropped":
                self.json_data["channel_tvart_url"] = i["url"]
                return
        for i in self.youtube_meta["thumbnails"]:
            if not i.get("width"):
                continue
            if i["width"] // i["height"] < 2 and not i["width"] == i["height"]:
                self.json_data["channel_tvart_url"] = i["url"]
                return

        return

    def _get_banner_art(self) -> None:
        """extract banner artwork"""
        for i in self.youtube_meta["thumbnails"]:
            if not i.get("width"):
                continue
            if i["width"] // i["height"] > 5:
                self.json_data["channel_banner_url"] = i["url"]
                return

    def get_channel_tabs(self, detect_removal=False) -> list[str]:
        """get channel tabs"""

        # Reuse tab metadata when the channel landing page omits the count.
        def read_followers(meta):
            if self.youtube_meta and not self.youtube_meta.get(
                "channel_follower_count"
            ):
                count = meta.get("channel_follower_count")
                if isinstance(count, int) and count > 0:
                    self.youtube_meta["channel_follower_count"] = count

        config_cp = self.config.copy()
        tabs = []
        for query_filter in VideoTypeEnum:
            if query_filter == VideoTypeEnum.UNKNOWN:
                continue

            videos = get_last_channel_videos(
                channel_id=self.youtube_id,
                config=config_cp,
                limit=1,
                query_filter=query_filter,
                on_tab=read_followers,
                detect_removal=detect_removal,
            )
            if videos:
                tabs.append(query_filter.value)

        return tabs

    def _video_fallback(self, fallback):
        """use video metadata as fallback"""
        print(f"{self.youtube_id}: fallback to video metadata")
        self.observation = public_metadata.observe(
            self.youtube_id,
            None,
            fallback.get("channel_follower_count"),
            {},
            int(datetime.now().timestamp()),
        )
        self.json_data = {
            "channel_active": False,
            "channel_last_refresh": self.observation["refresh"],
            "channel_subs": self.observation["count"],
            "channel_name": fallback["uploader"],
            "channel_id": self.youtube_id,
            "channel_subscribed": False,
            "channel_tags": [],
            "channel_tabs": VideoTypeEnum.values_known(),
        }

    def get_channel_art(self):
        """download channel art for new channels"""
        urls = (
            self.json_data.get("channel_thumb_url"),
            self.json_data.get("channel_banner_url"),
            self.json_data.get("channel_tvart_url"),
        )
        ThumbManager(self.youtube_id, item_type="channel").download(urls)

    def sync_to_videos(self):
        """sync new channel_dict to all videos of channel"""
        data = {
            "query": {
                "term": {"channel.channel_id": {"value": self.youtube_id}},
            },
            "script": {
                "lang": "painless",
                "params": {"channel": self.json_data},
                "source": "ctx._source.channel = params.channel",
            },
        }
        update_path = "ta_video/_update_by_query"
        response, status_code = ElasticWrap(update_path).post(data)
        if status_code not in [200, 201]:
            print(f"sync to videos failed with status code {status_code}")
            print(response)

    def change_subscribe(self, new_subscribe_state: bool):
        """change subscribe status"""
        if not self.json_data:
            self.build_json()

        # Allow the owner to try a restored channel.
        self.json_data.pop("channel_scan_suspended", None)
        self.json_data["channel_subscribed"] = new_subscribe_state
        self.upload_to_es()
        self.sync_to_videos()
        return self.json_data

    def delete_channel(self):
        """delete channel and all videos"""
        print(f"{self.youtube_id}: delete channel")
        self.get_from_es()
        if not self.json_data:
            raise FileNotFoundError

        ChannelDelete(json_data=self.json_data).delete()

    def index_channel_playlists(self, state):
        """Persist the ordered IDs once, then advance after each playlist."""
        self.get_from_es()
        if not self.json_data:
            return
        job = self.task.request.id
        ids = state.get("ids")
        if ids is None:
            name = self.json_data["channel_name"]
            self.task.send_progress([f"Finding playlists for {name}"])
            self.get_all_playlists()
            ids = refresh.due_ids(
                (p[0] for p in self.all_playlists), self.config
            )
            discovery.checkpoint(self.youtube_id, job, ids=ids)

        for idx in range(state["next"], len(ids)):
            if self.task.is_stopped():
                self.task.request.cv_stopped = True
                return
            self._notify_single_playlist(idx, len(ids))
            self._index_single_playlist(ids[idx])
            discovery.checkpoint(self.youtube_id, job, next=idx + 1)
            rand_sleep(self.config)

    def get_all_playlists(self):
        """get all playlists owned by this channel"""
        url = (
            f"https://www.youtube.com/channel/{self.youtube_id}"
            + "/playlists?view=1&sort=dd&shelf_id=0"
        )
        obs = {"skip_download": True, "extract_flat": True}
        playlists, _ = YtWrap(obs, self.config).extract(url)
        if not playlists:
            self.all_playlists = []
            return

        all_entries = [(i["id"], i["title"]) for i in playlists["entries"]]
        self.all_playlists = all_entries

    def _notify_single_playlist(self, idx, total):
        """send notification"""
        channel_name = self.json_data["channel_name"]
        message = [
            f"{channel_name} · Checking playlist {idx + 1} of {total}",
            "Indexing playlist details without adding downloads.",
        ]
        # The current playlist has not been checked yet.
        self.task.send_progress(message, progress=idx / total)

    def _index_single_playlist(self, playlist_id):
        """add single playlist if needed"""
        from playlist.src.index import YoutubePlaylist

        try:
            playlist = YoutubePlaylist(playlist_id)
            playlist.update_playlist()
        except ValueError as err:
            message = [
                f"{self.youtube_id}: skip failed playlist import",
                str(err),
            ]
            print(message)
            if self.task:
                self.task.send_progress(message)

    def get_channel_videos(self):
        """get all videos from channel"""
        data = {
            "query": {
                "term": {"channel.channel_id": {"value": self.youtube_id}}
            },
            "_source": ["youtube_id", "vid_type"],
        }
        all_videos = IndexPaginate("ta_video", data).get_results()
        return all_videos

    def get_overwrites(self) -> dict:
        """get all per channel overwrites"""
        return self.json_data.get("channel_overwrites", {})

    def set_overwrites(self, overwrites):
        """set per channel overwrites"""
        valid_keys = [
            "download_format",
            "autodelete_days",
            "index_playlists",
            "integrate_sponsorblock",
            "subscriptions_channel_size",
            "subscriptions_live_channel_size",
            "subscriptions_shorts_channel_size",
        ]

        to_write = self.json_data.get("channel_overwrites", {})
        for key, value in overwrites.items():
            if key not in valid_keys:
                raise ValueError(f"invalid overwrite key: {key}")

            if value is None:
                to_write.pop(key, None)
                continue

            to_write.update({key: value})

        self.json_data["channel_overwrites"] = to_write


class ChannelDelete(YouTubeItem):
    """delete and cleanup"""

    index_name = "ta_channel"

    def __init__(self, json_data):
        super().__init__(youtube_id=json_data["channel_id"])
        self.json_data = json_data

    def delete(self):
        """delete channel and all videos"""
        folder_path = self._get_folder_path()
        print(f"{self.youtube_id}: delete all media files")
        videos = IndexPaginate(
            "ta_video",
            {
                "query": {"term": {"channel.channel_id": self.youtube_id}},
                "_source": ["youtube_id", "title", "media_url"],
            },
        ).get_results()
        titles = {
            row["youtube_id"]: row.get("title")
            for row in videos
            if row.get("media_url")
            == f"{self.youtube_id}/{row['youtube_id']}.mp4"
        }
        try:
            for entry in folder_path.iterdir():
                if (
                    entry.suffix == ".mp4"
                    and entry.stem in titles
                    and not entry.is_symlink()
                ):
                    remove_media(
                        entry, self.youtube_id, entry.stem, titles[entry.stem]
                    )
                else:
                    entry.unlink()
            folder_path.rmdir()
        except FileNotFoundError:
            print(f"no videos found for {folder_path}")

        print(f"{self.youtube_id}: delete indexed playlists")
        self._delete_playlists()
        print(f"{self.youtube_id}: delete indexed videos")
        self._delete_es_videos()
        self._delete_es_comments()
        self._delete_es_subtitles()
        self.del_in_es()

    def _get_folder_path(self):
        """get folder where media files get stored"""
        return child_path(
            EnvironmentSettings.MEDIA_DIR, media_id(self.youtube_id)
        )

    def _delete_es_videos(self):
        """delete all channel documents from elasticsearch"""
        data = {
            "query": {
                "term": {"channel.channel_id": {"value": self.youtube_id}}
            }
        }
        _, _ = ElasticWrap("ta_video/_delete_by_query").post(data)

    def _delete_es_comments(self):
        """delete all comments from this channel"""
        data = {
            "query": {
                "term": {"comment_channel_id": {"value": self.youtube_id}}
            }
        }
        _, _ = ElasticWrap("ta_comment/_delete_by_query").post(data)

    def _delete_es_subtitles(self):
        """delete all subtitles from this channel"""
        data = {
            "query": {
                "term": {"subtitle_channel_id": {"value": self.youtube_id}}
            }
        }
        _, _ = ElasticWrap("ta_subtitle/_delete_by_query").post(data)

    def _delete_playlists(self):
        """delete all indexed playlist from es"""
        from playlist.src.index import YoutubePlaylist

        all_playlists = self._get_indexed_playlists()
        for playlist in all_playlists:
            YoutubePlaylist(playlist["playlist_id"]).delete_metadata()

    def _get_indexed_playlists(self, active_only=False):
        """get all indexed playlists from channel"""
        must_list = [
            {"term": {"playlist_channel_id": {"value": self.youtube_id}}}
        ]
        if active_only:
            must_list.append({"term": {"playlist_active": {"value": True}}})

        data = {"query": {"bool": {"must": must_list}}}

        all_playlists = IndexPaginate("ta_playlist", data).get_results()
        return all_playlists


def channel_overwrites(channel_id, overwrites):
    """collection to overwrite settings per channel"""
    channel = YoutubeChannel(channel_id)
    channel.build_json()
    channel.set_overwrites(overwrites)
    channel.upload_to_es()
    channel.sync_to_videos()

    return channel.json_data
