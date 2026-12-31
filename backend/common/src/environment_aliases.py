"""Accept ChannelVault deployment names at the legacy settings boundary."""

from django.core.exceptions import ImproperlyConfigured

# Keep unrelated CV_* integrations and internal TA_* settings out of the map.
APP_OPTIONS = {
    "HOST",
    "USERNAME",
    "PASSWORD",
    "PASSWORD_FILE",
    "PORT",
    "BIND_HOST",
    "AUTO_UPDATE_YTDLP",
    "APP_DIR",
    "CACHE_DIR",
    "MEDIA_DIR",
    "LOGIN_AUTH_MODE",
    "ENABLE_AUTH_PROXY",
    "AUTH_PROXY_USERNAME_HEADER",
    "AUTH_PROXY_LOGOUT_URL",
    "LDAP",
}


def apply_aliases(env):
    """Validate all aliases before making them visible to existing readers."""
    aliases = {}
    for key, value in env.items():
        if not key.startswith("CV_"):
            continue
        option = key[3:]
        if option not in APP_OPTIONS and not option.startswith("LDAP_"):
            continue
        legacy = "TA_" + option
        if legacy in env and env[legacy] != value:
            raise ImproperlyConfigured(f"Conflicting {key} and {legacy}.")
        aliases[legacy] = value
    env.update(aliases)
