"""start backend python application, read env var"""

from os import environ

import uvicorn
from common.src.environment_aliases import apply_aliases

apply_aliases(environ)

LOG_LEVEL = "info" if environ.get("DJANGO_DEBUG") else "error"
PORT = int(environ.get("TA_PORT", 8000))

if __name__ == "__main__":
    uvicorn.run(
        "config.asgi:application",
        host=environ.get("TA_BIND_HOST", "127.0.0.1"),
        port=PORT,
        workers=4,
        log_level=LOG_LEVEL,
        reload=False,
    )
