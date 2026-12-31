"""Test the actual startup settings in fresh processes without host secrets."""

import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from common.src.environment_aliases import apply_aliases
from django.core.exceptions import ImproperlyConfigured

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("prefix", ["TA_", "CV_"])
@pytest.mark.parametrize("file_secret", [True, False])
def test_bootstrap_settings(tmp_path, prefix, file_secret):
    password = secrets.token_hex(24)
    env = {
        "PYTHONPATH": str(BACKEND),
        prefix + "USERNAME": "operator",
        prefix + "HOST": "https://archive.example",
        prefix + "CACHE_DIR": str(tmp_path),
        prefix + "PORT": "8099",
        prefix + "LOGIN_AUTH_MODE": "local",
    }
    if file_secret:
        path = tmp_path / "admin"
        path.write_text(password + "\n")
        env[prefix + "PASSWORD_FILE"] = str(path)
    else:
        env[prefix + "PASSWORD"] = password
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
import sys
from common.src.env_settings import EnvironmentSettings as settings
assert settings.TA_PASSWORD == sys.stdin.read()
assert settings.TA_USERNAME == 'operator'
assert settings.TA_PORT == 8099
assert settings.CACHE_DIR == os.getcwd()
assert os.environ['TA_HOST'] == 'https://archive.example'
assert os.environ['TA_LOGIN_AUTH_MODE'] == 'local'
settings().print_generic()
""",
        ],
        cwd=tmp_path,
        env=env,
        input=password,
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0
    assert password not in result.stdout + result.stderr


def test_mixed_names_preserve_existing_settings_and_integrations():
    env = {
        "TA_USERNAME": "owner",
        "CV_HOST": "localhost",
        "TA_HOST": "localhost",
        "CV_LDAP_BIND_PASSWORD_FILE": "/run/secrets/ldap",
        "CV_PLEX_TOKEN_FILE": "/run/secrets/plex",
        "CV_ENABLE_AUTH_PROXY": "1",
        "CV_AUTO_UPDATE_YTDLP": "release",
    }
    apply_aliases(env)
    assert env["TA_USERNAME"] == "owner"
    assert env["TA_LDAP_BIND_PASSWORD_FILE"] == "/run/secrets/ldap"
    assert env["TA_ENABLE_AUTH_PROXY"] == "1"
    assert env["TA_AUTO_UPDATE_YTDLP"] == "release"
    assert "TA_PLEX_TOKEN_FILE" not in env


def test_conflicting_aliases_do_not_print_values_or_partially_apply():
    env = {
        "CV_PORT": "8099",
        "CV_PASSWORD": secrets.token_hex(),
        "TA_PASSWORD": secrets.token_hex(),
    }
    with pytest.raises(ImproperlyConfigured) as error:
        apply_aliases(env)
    assert str(error.value) == "Conflicting CV_PASSWORD and TA_PASSWORD."
    assert "TA_PORT" not in env


@pytest.mark.parametrize("direct,file", [("TA", "CV"), ("CV", "TA")])
def test_direct_and_file_secrets_cannot_be_combined(monkeypatch, direct, file):
    from common.src.credentials import CredentialError, secret

    env = {
        direct + "_PASSWORD": secrets.token_hex(),
        file + "_PASSWORD_FILE": "invalid",
    }
    apply_aliases(env)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(CredentialError, match="Choose either"):
        secret("TA_PASSWORD")
