"""
functionality:
- handle watched state for videos, channels and playlists
"""

from datetime import datetime

from common.src.es_connect import ElasticWrap
from common.src.ta_redis import RedisArchivist
from common.src.urlparser import Parser


class WatchState:
    """handle watched checkbox for videos and channels"""

    def __init__(self, youtube_id: str, is_watched: bool, user_id: int):
        self.youtube_id = youtube_id
        self.is_watched = is_watched
        self.user_id = user_id
        self.stamp = int(datetime.now().timestamp())
        self.pipeline = f"_ingest/pipeline/watch_{youtube_id}"

    def change(self):
        """change watched state of item(s)"""
        print(f"{self.youtube_id}: change watched state to {self.is_watched}")
        url_type = self._dedect_type()
        if url_type == "video":
            self.change_vid_state()
            return

        if url_type == "channel":
            self.reset_channel_progress()
        playlist_ids = None
        if url_type == "playlist":
            playlist_ids = self.reset_playlist_progress()
            if not playlist_ids:
                return

        self._add_pipeline()
        path = f"ta_video/_update_by_query?pipeline=watch_{self.youtube_id}"
        data = self._build_update_data(playlist_ids)
        try:
            result, code = ElasticWrap(path + "&refresh=true").post(data)
            if (
                code != 200
                or result.get("failures")
                or result.get("timed_out")
            ):
                raise ValueError("Failed to update watched status")
        finally:
            self._delete_pipeline()

    def _dedect_type(self):
        """find youtube id type"""
        url_process = Parser(self.youtube_id).parse()
        url_type = url_process[0]["type"]
        return url_type

    def change_vid_state(self):
        """change watched state of video"""
        # The lists reload from search immediately after the toggle returns.
        path = f"ta_video/_update/{self.youtube_id}?refresh=true"
        data = {"doc": {"player": {"watched": self.is_watched}}}
        if self.is_watched:
            data["doc"]["player"]["watched_date"] = self.stamp
        response, status_code = ElasticWrap(path).post(data=data)
        key = f"{self.user_id}:progress:{self.youtube_id}"
        RedisArchivist().del_message(key)
        if status_code != 200:
            print(response)
            raise ValueError("failed to mark video as watched")

    def reset_channel_progress(self):
        """reset channel progress positions"""
        from channel.src.index import YoutubeChannel

        videos = YoutubeChannel(self.youtube_id).get_channel_videos()
        video_ids = [i["youtube_id"] for i in videos]
        self._reset_list(video_ids)

    def reset_playlist_progress(self):
        """reset playlist progress positions"""
        from playlist.src.index import YoutubePlaylist

        playlist = YoutubePlaylist(self.youtube_id)
        playlist.get_from_es()
        if not playlist.json_data:
            return []
        ids = list(
            dict.fromkeys(
                r["youtube_id"]
                for r in playlist.json_data["playlist_entries"]
                if r.get("youtube_id")
            )
        )
        self._reset_list(set(ids))
        return ids

    def _reset_list(self, video_ids: list[str] | set[str]):
        """reset list of video ids"""
        redis_con = RedisArchivist()
        all_ids = redis_con.list_keys(f"{self.user_id}:progress")
        for progress_id in all_ids:
            video_id = progress_id.split(":")[-1]
            if video_id in video_ids:
                redis_con.del_message(progress_id)

    def _build_update_data(self, playlist_ids):
        """Use the same playlist snapshot for progress and watched state."""
        scope = (
            {"ids": {"values": playlist_ids}}
            if playlist_ids is not None
            else {"term": {"channel.channel_id": {"value": self.youtube_id}}}
        )
        return {
            "query": {
                "bool": {
                    "must": [
                        scope,
                        {
                            "term": {
                                "player.watched": {
                                    "value": not self.is_watched
                                }
                            }
                        },
                    ],
                }
            }
        }

    def _add_pipeline(self):
        """add ingest pipeline"""
        data = {
            "description": f"{self.youtube_id}: watched {self.is_watched}",
            "processors": [
                {
                    "set": {
                        "field": "player.watched",
                        "value": self.is_watched,
                    }
                },
                {
                    "set": {
                        "field": "player.watched_date",
                        "value": self.stamp,
                    }
                },
            ],
        }
        _, _ = ElasticWrap(self.pipeline).put(data)

    def _delete_pipeline(self):
        """delete pipeline"""
        ElasticWrap(self.pipeline).delete()
