"""Keep tests independent of deployment credentials and persistent cache."""

import os
import secrets
from tempfile import TemporaryDirectory

# Settings read the cache path at import time. Give worker tests a real,
# isolated parent for channel locks before Django loads any app modules.
_cache = TemporaryDirectory(prefix="channelvault-tests-")
os.environ.pop("CV_CACHE_DIR", None)
os.environ["TA_CACHE_DIR"] = _cache.name

os.environ.pop("CHANNELVAULT_SECRET_KEY_FILE", None)
os.environ["CHANNELVAULT_SECRET_KEY"] = secrets.token_urlsafe(48)

for name in (
    "CHANNELVAULT_CREDENTIAL_KEY",
    "CV_MEMBERSHIP_TOKEN",
    "CV_YOUTUBE_COOKIES",
    "CV_PLEX_TOKEN",
):
    os.environ.pop(name, None)
    os.environ.pop(name + "_FILE", None)
