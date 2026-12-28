"""Deployment secrets and authenticated storage of integration credentials."""

import fcntl
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken
from django.core.exceptions import ImproperlyConfigured

KEY = "CHANNELVAULT_CREDENTIAL_KEY"
PREFIX = "cv-secret:v1:"
SLOTS = {"cookie", "cookie_temp", "MB:KEY"}


class CredentialError(ImproperlyConfigured):
    """Safe to report without including the input or the source path."""


def managed(name):
    return name in os.environ or name + "_FILE" in os.environ


def secret(name, default=None):
    """An explicit invalid source must never fall back to a stored value."""
    value = os.environ.get(name)
    source = os.environ.get(name + "_FILE")
    if source is not None and value is not None:
        raise CredentialError(f"Choose either {name} or {name}_FILE.")
    if source is not None:
        try:
            file = Path(source)
            if not file.is_file():
                raise CredentialError(f"Invalid {name}_FILE.")
            value = file.read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, ValueError):
            raise CredentialError(f"Cannot read {name}_FILE.") from None
    if value is None:
        return default
    if not value.strip():
        raise CredentialError(f"Empty {name}.")
    return value


def _local_key(create):
    """Only the first write may initialize a fresh private directory."""
    from common.src.env_settings import EnvironmentSettings

    root = Path(EnvironmentSettings.CACHE_DIR)
    directory = root / ".channelvault-credentials"
    path = directory / "key"
    lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if create and not directory.exists():
            directory.mkdir(mode=0o700)
            with NamedTemporaryFile(dir=directory) as temp:
                temp.write(Fernet.generate_key())
                temp.flush()
                os.fsync(temp.fileno())
                os.link(temp.name, path)
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
        ):
            raise CredentialError("Insecure credential directory.")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as key:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
            ):
                raise CredentialError("Insecure credential key file.")
            return key.read().strip()
    finally:
        os.close(lock)


def _cipher(create):
    try:
        external = secret(KEY)
        raw = external.encode("ascii") if external else _local_key(create)
        return Fernet(raw)
    except (ValueError, OSError):
        raise CredentialError("Check the credential encryption key.") from None


def ensure_key():
    """Initialize or validate the key without returning it."""
    _cipher(True)


def seal(slot, value):
    if not value.strip():
        raise CredentialError("Cannot store an empty credential.")
    data = (slot + "\0" + value).encode()
    return PREFIX + _cipher(True).encrypt(data).decode("ascii")


def reveal(slot, stored):
    """Read legacy entries until the operator explicitly converts them."""
    if not stored or not stored.startswith("cv-secret:"):
        return stored
    if stored.startswith(PREFIX):
        try:
            payload = _cipher(False).decrypt(
                stored.removeprefix(PREFIX).encode()
            )
            name, sep, value = payload.decode().partition("\0")
            if sep and name == slot and value:
                return value
        except (InvalidToken, UnicodeError):
            pass
    raise CredentialError(
        "Cannot decrypt credential. Verify the key and slot."
    )
