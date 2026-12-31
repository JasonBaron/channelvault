"""
Functionality:
- read and write application config backed by ES
- encapsulate persistence of application properties
"""

from os import environ

from common.src.credentials import secret
from common.src.environment_aliases import apply_aliases

try:
    from dotenv import load_dotenv

    print("loading local dotenv")
    load_dotenv(".env")
except ModuleNotFoundError:
    pass


apply_aliases(environ)


class EnvironmentSettings:
    """
    Handle settings for the application that are driven from the environment.
    These will not change when the user is using the application.
    These settings are only provided only on startup.
    """

    DISABLE_STATIC_AUTH: bool = bool(environ.get("DISABLE_STATIC_AUTH"))
    TZ: str = str(environ.get("TZ", "UTC"))
    TA_PORT: int = int(environ.get("TA_PORT", False))
    TA_USERNAME: str = str(environ.get("TA_USERNAME"))
    TA_PASSWORD: str = secret("TA_PASSWORD", "")

    # Application Paths
    MEDIA_DIR: str = str(environ.get("TA_MEDIA_DIR", "/youtube"))
    APP_DIR: str = str(environ.get("TA_APP_DIR", "/app"))
    CACHE_DIR: str = str(environ.get("TA_CACHE_DIR", "/cache"))

    # Redis
    REDIS_CON: str = (
        ""
        if environ.get("REDIS_CON") == "" and "REDIS_CON_FILE" not in environ
        else secret("REDIS_CON", "None")
    )
    REDIS_NAME_SPACE: str = str(environ.get("REDIS_NAME_SPACE", "ta:"))

    # ElasticSearch
    ES_URL: str = str(environ.get("ES_URL"))
    ES_PASS: str = secret("ELASTIC_PASSWORD", "")
    ES_USER: str = str(environ.get("ELASTIC_USER", "elastic"))
    ES_SNAPSHOT_DIR: str = str(
        environ.get(
            "ES_SNAPSHOT_DIR", "/usr/share/elasticsearch/data/snapshot"
        )
    )
    ES_DISABLE_VERIFY_SSL: bool = bool(environ.get("ES_DISABLE_VERIFY_SSL"))

    def get_cache_root(self):
        """get root for web server"""
        if self.CACHE_DIR.startswith("/"):
            return self.CACHE_DIR

        return f"/{self.CACHE_DIR}"

    def get_media_root(self):
        """get root for media folder"""
        if self.MEDIA_DIR.startswith("/"):
            return self.MEDIA_DIR

        return f"/{self.MEDIA_DIR}"

    def print_generic(self):
        """print generic env vars"""
        print(f"""
            TZ: {self.TZ}
            DISABLE_STATIC_AUTH: {self.DISABLE_STATIC_AUTH}
            CV_PORT: {self.TA_PORT}
            CV_USERNAME: {self.TA_USERNAME}
            CV_PASSWORD: *****""")

    def print_paths(self):
        """debug paths set"""
        print(f"""
            MEDIA_DIR: {self.MEDIA_DIR}
            APP_DIR: {self.APP_DIR}
            CACHE_DIR: {self.CACHE_DIR}""")

    def print_redis_conf(self):
        """debug redis conf paths"""
        print(f"""
            REDIS_CON: *****
            REDIS_NAME_SPACE: {self.REDIS_NAME_SPACE}""")

    def print_es_paths(self):
        """debug es conf"""
        print(f"""
            ES_URL: *****
            ES_PASS: *****
            ES_USER: {self.ES_USER}
            ES_SNAPSHOT_DIR: {self.ES_SNAPSHOT_DIR}
            ES_DISABLE_VERIFY_SSL: {self.ES_DISABLE_VERIFY_SSL}""")

    def print_all(self):
        """print all"""
        self.print_generic()
        self.print_paths()
        self.print_redis_conf()
        self.print_es_paths()
