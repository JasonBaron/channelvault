"""Persistent Django signing key, independent of login credentials."""

import os
import secrets
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.exceptions import ImproperlyConfigured

SETTING = "CHANNELVAULT_SECRET_KEY"
KEY_FILE = ".channelvault-signing-key"


def _validate(value):
    key = value.strip()
    if (
        len(key) < 50
        or len(set(key)) < 5
        or key.startswith("django-insecure-")
    ):
        raise ImproperlyConfigured("Invalid ChannelVault signing key.")
    return key


def _read_private(path):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ImproperlyConfigured(
                "Signing key must be an owner-only regular file."
            )
        return _validate(handle.read().decode("ascii"))


def _persistent_key(directory):
    path = Path(directory) / KEY_FILE
    try:
        return _read_private(path)
    except FileNotFoundError:
        pass

    # Publish a complete 0600 file without replacing a concurrent winner.
    with NamedTemporaryFile(dir=directory) as tmp:
        tmp.write(secrets.token_urlsafe(48).encode("ascii"))
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    return _read_private(path)


def signing_key(directory):
    """Use an explicit secret or initialize the persistent cache once."""
    value = os.environ.get(SETTING)
    filename = os.environ.get(SETTING + "_FILE")
    if value is not None and filename is not None:
        raise ImproperlyConfigured("Configure only one signing key source.")
    try:
        if value is not None:
            return _validate(value)
        if filename is not None:
            return _validate(Path(filename).read_text(encoding="utf-8"))
        return _persistent_key(directory)
    except (OSError, UnicodeError):
        raise ImproperlyConfigured(
            "Cannot load the signing key. Check the cache and secret file."
        ) from None
