"""
Functionality:
- read and write config
- load config variables into redis
"""

from copy import deepcopy
from typing import Literal, TypedDict

from appsettings.src.snapshot import ElasticSnapshot
from common.src.es_connect import ElasticWrap
from common.src.ta_redis import RedisArchivist


class SubscriptionsConfigType(TypedDict):
    """describes subscriptions config"""

    channel_size: int
    live_channel_size: int
    shorts_channel_size: int
    playlist_size: int
    playlist_refresh_hours: int | None
    channel_playlist_refresh_hours: int | None
    auto_start: bool
    extract_flat: bool


class DownloadsConfigType(TypedDict):
    """describes downloads config"""

    limit_speed: int | None
    limit_percent: float | None
    limit_reference_mbps: float | None
    sleep_interval: int | None
    autodelete_days: int | None
    format: str | None
    format_sort: str | None
    add_metadata: bool
    subtitle: str | None
    subtitle_source: Literal["user", "auto"] | None
    subtitle_index: bool
    comment_max: str | None
    comment_sort: Literal["top", "new"] | None
    cookie_import: bool
    pot_provider_url: str | None
    throttledratelimit: int | None
    extractor_lang: str | None
    integrate_ryd: bool
    integrate_sponsorblock: bool


class ApplicationConfigType(TypedDict):
    """describes application config"""

    enable_snapshot: bool
    enable_cast: bool
    update_channel: str


class AppConfigType(TypedDict):
    """combined app config type"""

    subscriptions: SubscriptionsConfigType
    downloads: DownloadsConfigType
    application: ApplicationConfigType


class SettingsWriteError(RuntimeError):
    """A settings update was not acknowledged by the index."""


class AppConfig:
    """handle application variables"""

    ES_PATH = "ta_config/_doc/appsettings"
    ES_UPDATE_PATH = "ta_config/_update/appsettings"
    CONFIG_DEFAULTS: AppConfigType = {
        "subscriptions": {
            "channel_size": 50,
            "live_channel_size": 50,
            "shorts_channel_size": 50,
            "playlist_size": 50,
            "playlist_refresh_hours": None,
            "channel_playlist_refresh_hours": None,
            "auto_start": False,
            "extract_flat": False,
        },
        "downloads": {
            "limit_speed": None,
            "limit_percent": None,
            "limit_reference_mbps": None,
            "sleep_interval": 10,
            "autodelete_days": None,
            "format": None,
            "format_sort": None,
            "add_metadata": False,
            "subtitle": None,
            "subtitle_source": None,
            "subtitle_index": False,
            "comment_max": None,
            "comment_sort": "top",
            "cookie_import": False,
            "pot_provider_url": None,
            "throttledratelimit": None,
            "extractor_lang": None,
            "integrate_ryd": False,
            "integrate_sponsorblock": False,
        },
        "application": {
            "enable_snapshot": True,
            "enable_cast": False,
            "update_channel": "auto",
        },
    }

    def __init__(self):
        self.config = self.get_config()

    def get_config(self) -> AppConfigType:
        """get config from ES"""
        response, status_code = ElasticWrap(self.ES_PATH).get()
        if not status_code == 200:
            raise ValueError(f"no config found at {self.ES_PATH}")

        return response["_source"]

    def update_config(self, data: dict) -> AppConfigType:
        """update single config value"""
        new_config = deepcopy(self.config)
        for key, value in data.items():
            if (
                isinstance(value, dict)
                and key in new_config
                and isinstance(new_config[key], dict)
            ):
                new_config[key].update(value)
            else:
                new_config[key] = value

        self._save(new_config)
        self.post_process_updated(data)

        return new_config

    def _save(self, document):
        # Index errors can echo the submitted settings. Never log the body.
        _, status = ElasticWrap(self.ES_PATH).post(document, print_error=False)
        if status not in (200, 201):
            raise SettingsWriteError("Could not save application settings.")
        self.config = document

    def post_process_updated(self, data: dict) -> None:
        """apply hooks for some config keys"""
        snapshot_conf = data.get("application", {}).get("enable_snapshot")
        if snapshot_conf is True:
            ElasticSnapshot().setup()
        elif snapshot_conf is False:
            ElasticSnapshot().teardown()

    @staticmethod
    def _fail_message(message_line):
        """notify our failure"""
        key = "message:setting"
        message = {
            "status": key,
            "group": "setting:application",
            "level": "error",
            "title": "Cookie import failed",
            "messages": [message_line],
            "id": "0000",
        }
        RedisArchivist().set_message(key, message=message, expire=True)

    def sync_defaults(self):
        """sync defaults at startup, needs to be called with __new__"""
        return ElasticWrap(self.ES_PATH).post(
            self.CONFIG_DEFAULTS, print_error=False
        )

    def add_new_defaults(self) -> list[str]:
        """add new default config values to ES, called at startup"""
        updated = []
        for key, value in self.CONFIG_DEFAULTS.items():
            if key not in self.config:
                # complete new key
                self.update_config({key: value})
                updated.append(str({key: value}))
                continue

            for sub_key, sub_value in value.items():  # type: ignore
                if sub_key not in self.config[key]:
                    # new partial key
                    to_update = {key: {sub_key: sub_value}}
                    self.update_config(to_update)
                    updated.append(str(to_update))

        return updated

    def clear_old_keys(self) -> list[str]:
        """clear old unused keys"""
        cleared = []
        new_config = deepcopy(self.config)
        for key in list(new_config):
            if key not in self.CONFIG_DEFAULTS:
                # complete key removed
                del new_config[key]
                cleared.append(key)
                continue

            expected_keys = set(
                self.CONFIG_DEFAULTS[key].keys()  # type: ignore
            )
            is_keys = set(list(self.config[key].keys()))

            for to_delete in is_keys - expected_keys:
                new_config[key].pop(to_delete)
                cleared.append(f"{key}.{to_delete}")

        if not cleared:
            return []

        self._save(new_config)

        return cleared
