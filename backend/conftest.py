"""Keep tests independent of deployment credentials and persistent cache."""

import os
import secrets

os.environ.pop("CHANNELVAULT_SECRET_KEY_FILE", None)
os.environ["CHANNELVAULT_SECRET_KEY"] = secrets.token_urlsafe(48)
