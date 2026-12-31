"""
functionality:
- base class to make all calls to yt-dlp
- handle yt-dlp errors
"""

from datetime import datetime
from http import cookiejar
from io import StringIO
from os import path

import yt_dlp
from appsettings.src.config import AppConfig
from common.src.credentials import managed, secret
from common.src.env_settings import EnvironmentSettings
from common.src.helper import deep_merge
from common.src.ta_redis import RedisArchivist
from django.conf import settings
from download.src import scan_pacing
from download.src.verification import VerificationRequired
from yt_dlp.networking.exceptions import RequestError


class YtWrap:
    """wrap calls to yt"""

    BOT_MESSAGES = [
        "not a bot",
    ]
    BOT_ERROR_LOG = "YouTube requires sign-in verification."

    OBS_BASE = {
        "default_search": "ytsearch",
        "quiet": True,
        "socket_timeout": 10,
        "extractor_retries": 3,
        "retries": 10,
        "cachedir": path.abspath(
            path.join(EnvironmentSettings.CACHE_DIR, "ytdlp")
        ),
        "plugin_dirs": [],
    }

    def __init__(self, obs_request, config=False):
        self.obs_request = obs_request
        self.config = config
        self.build_obs()

    def build_obs(self):
        """build yt-dlp obs"""
        self.obs = self.OBS_BASE.copy()
        deep_merge(self.obs, self.obs_request)
        if self.config:
            if "cookiefile" not in self.obs_request:
                self._add_cookie()
            self._add_potoken_url()

        if getattr(settings, "DEBUG", False):
            del self.obs["quiet"]

    def _add_cookie(self):
        """add cookie if enabled"""
        if CookieHandler.locked() or self.config["downloads"]["cookie_import"]:
            cookie_io = CookieHandler(self.config).get()
        else:
            cookie_io = CookieHandler(self.config).get("cookie_temp")

        self.obs["cookiefile"] = cookie_io

    def _add_potoken_url(self):
        """add bgutils token url"""
        if pot_provider_url := self.config["downloads"].get(
            "pot_provider_url"
        ):
            deep_merge(
                self.obs,
                {
                    "extractor_args": {
                        "youtubepot-bgutilhttp": {
                            "base_url": [pot_provider_url]
                        }
                    }
                },
            )
            return

        # from fork: https://github.com/bbilly1/bgutil-ytdlp-pot-provider
        deep_merge(
            self.obs,
            {
                "extractor_args": {
                    "youtubepot-bgutilhttp": {"disable": ["True"]}
                }
            },
        )

    def download(self, url):
        """make download request"""
        self.obs.update({"check_formats": "selected"})
        with yt_dlp.YoutubeDL(self.obs) as ydl:
            try:
                ydl.download([url])
            except yt_dlp.utils.DownloadError as err:
                if "Temporary failure in name resolution" in str(err):
                    raise ConnectionError("lost the internet, abort!") from err
                if any(m in str(err).lower() for m in self.BOT_MESSAGES):
                    print(self.BOT_ERROR_LOG)
                    raise VerificationRequired(self.BOT_ERROR_LOG) from None

                print(f"{url}: failed to download with message {err}")
                return False, str(err)

        self._validate_cookie()

        return True, True

    def fetch_text(self, url: str) -> tuple[str | None, str | None]:
        """fetch a URL as UTF-8 text in memory, returning text and error"""
        try:
            with yt_dlp.YoutubeDL(self.obs) as ydl:
                with ydl.urlopen(url) as response:
                    text = response.read().decode("utf-8")
        except (
            RequestError,
            cookiejar.LoadError,
            yt_dlp.utils.DownloadError,
            UnicodeDecodeError,
        ) as err:
            print(f"{url}: failed to fetch text: {err}")
            return None, str(err)

        self._validate_cookie()

        return text, None

    def extract(self, url) -> tuple[dict | None, str | None]:
        """
        make extract request
        returns response, error
        """
        pacer = scan_pacing.active.get()
        options = self.obs
        if pacer:
            # The built-in delay applies after the first webpage request.
            # Only the scan worker retries, so cooldowns cannot multiply.
            options = {
                **options,
                "retries": 0,
                "extractor_retries": 0,
                "sleep_interval_requests": 0.75,
            }

        def request():
            with yt_dlp.YoutubeDL(options) as ydl:
                return ydl.extract_info(url)

        try:
            response = pacer.extract(request) if pacer else request()
        except cookiejar.LoadError:
            # Parser errors can include an entire cookie line.
            return None, "Invalid YouTube cookie file."
        except (
            yt_dlp.utils.ExtractorError,
            yt_dlp.utils.DownloadError,
        ) as err:
            return self._extraction_error(err)

        # A candidate session must stay private until validation succeeds.
        if "cookiefile" not in self.obs_request:
            self._validate_cookie()

        return response, None

    def _extraction_error(self, err):
        """Keep unavailable tabs and verification separate from throttling."""
        if "This channel does not have a" in str(err):
            return None, None
        if "Temporary failure in name resolution" in str(err):
            raise ConnectionError("lost the internet, abort!") from err
        if any(m in str(err).lower() for m in self.BOT_MESSAGES):
            raise VerificationRequired(self.BOT_ERROR_LOG) from None
        return None, str(err)

    def _validate_cookie(self):
        """check cookie and write it back for next use"""
        if CookieHandler.locked() or not self.obs.get("cookiefile"):
            # empty in tests
            return

        self.obs["cookiefile"].seek(0)
        new_cookie = self.obs["cookiefile"].read().strip("\x00")

        if self.config["downloads"]["cookie_import"]:
            cookie_key = "cookie"
            expire = False
        else:
            cookie_key = "cookie_temp"
            expire = 60 * 30  # 30 min

        old_cookie = RedisArchivist().get_message_str(cookie_key)
        if new_cookie and old_cookie != new_cookie:
            print(f"refreshed stored {cookie_key}")
            RedisArchivist().set_message(
                cookie_key, new_cookie, expire=expire, save=True
            )


class CookieHandler:
    """handle youtube cookie for yt-dlp"""

    COOKIE_EMPTY = "# Netscape HTTP Cookie File\n"

    def __init__(self, config):
        self.cookie_io = False
        self.config = config

    @staticmethod
    def locked():
        return managed("CV_YOUTUBE_COOKIES")

    def get(self, message_str: str = "cookie"):
        """get cookie io stream"""
        if self.locked():
            cookie = secret("CV_YOUTUBE_COOKIES") + "\n"
        else:
            cookie = RedisArchivist().get_message_str(message_str)
        self.cookie_io = StringIO(cookie or self.COOKIE_EMPTY)
        return self.cookie_io

    def set_cookie(self, cookie):
        """set cookie str and activate in config"""
        if self.locked():
            raise ValueError("Managed by deployment.")
        cookie_clean = cookie.strip("\x00")
        RedisArchivist().del_message("cookie:valid")
        RedisArchivist().set_message("cookie", cookie_clean, save=True)
        AppConfig().update_config({"downloads": {"cookie_import": True}})
        self.config["downloads"]["cookie_import"] = True
        print("[cookie]: activated and stored in Redis")

    @staticmethod
    def revoke():
        """revoke cookie"""
        if CookieHandler.locked():
            raise ValueError("Managed by deployment.")
        RedisArchivist().del_message("cookie", save=True)
        RedisArchivist().del_message("cookie:valid")
        AppConfig().update_config({"downloads": {"cookie_import": False}})
        print("[cookie]: revoked")

    def validate(self, *, force=False, candidate: str | None = None) -> bool:
        """Only background checks may reuse a previous result."""
        if not force and candidate is None and not self.locked():
            validation = RedisArchivist().get_message_dict("cookie:valid")
            if "status" in validation:
                return bool(validation["status"])

        print("[cookie] validating cookie")
        obs_request: dict = {
            "skip_download": True,
            "extract_flat": True,
        }
        if candidate is not None:
            obs_request["cookiefile"] = StringIO(candidate.strip("\x00"))
        validator = YtWrap(obs_request, self.config)
        response, _ = validator.extract("LL")
        modified = validator.obs["cookiefile"].getvalue().strip("\x00")
        if candidate is not None:
            if not response or not modified:
                return False
            self.set_cookie(modified)
        self.store_validation(bool(response))

        # update in redis to avoid expiring
        if (
            candidate is None
            and modified
            and not self.locked()
            and self.config["downloads"]["cookie_import"]
        ):
            RedisArchivist().set_message("cookie", modified)

        if not response:
            mess_dict = {
                "status": "message:download",
                "level": "error",
                "title": "Cookie validation failed, exiting...",
                "message": "Check your YouTube cookie and retry.",
            }
            RedisArchivist().set_message(
                "message:download", mess_dict, expire=4
            )
            print("[cookie]: validation failed, exiting...")

        print(f"[cookie]: validation success: {bool(response)}")
        return bool(response)

    @staticmethod
    def store_validation(response):
        """remember last validation"""
        now = datetime.now()
        message = {
            "status": response,
            "validated": int(now.timestamp()),
            "validated_str": now.strftime("%Y-%m-%d %H:%M"),
        }
        RedisArchivist().set_message("cookie:valid", message, expire=3600)
