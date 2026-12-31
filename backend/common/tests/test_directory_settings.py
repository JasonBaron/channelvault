"""Exercise LDAP configuration without contacting a directory."""

import os
import runpy
from types import SimpleNamespace
from unittest.mock import Mock, patch

import django
import ldap
import pytest
from django_auth_ldap.backend import populate_user

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()


def settings(**overrides):
    values = {
        "TA_LDAP_USER_BASE": "ou=staff,dc=example,dc=test",
        "TA_LDAP_USER_FILTER": "(objectClass=person)",
        **{"TA_LDAP_" + key: value for key, value in overrides.items()},
    }
    with patch.dict(os.environ, values, clear=True):
        return runpy.run_module("config.ldap_settings")


@pytest.mark.parametrize("value", ["", "0", "false", " OFF ", "no", "typo"])
def test_directory_certificates_stay_checked(value):
    config = settings(DISABLE_CERT_CHECK=value)
    assert "AUTH_LDAP_GLOBAL_OPTIONS" not in config


@pytest.mark.parametrize("value", ["1", " YES ", "true", "on"])
def test_explicit_legacy_opt_out(value):
    config = settings(DISABLE_CERT_CHECK=value)
    assert config["AUTH_LDAP_GLOBAL_OPTIONS"] == {
        ldap.OPT_X_TLS_REQUIRE_CERT: ldap.OPT_X_TLS_NEVER
    }


def test_search_defaults_and_file_bind(tmp_path):
    bind = tmp_path / "bind"
    bind.write_text("example-only\n")
    config = settings(BIND_PASSWORD_FILE=str(bind))
    assert config["AUTH_LDAP_BIND_PASSWORD"] == "example-only"
    assert "AUTH_LDAP_GLOBAL_OPTIONS" not in config
    search = config["AUTH_LDAP_USER_SEARCH"]
    assert search.scope == ldap.SCOPE_SUBTREE
    assert search.base_dn == "ou=staff,dc=example,dc=test"
    assert search.filterstr == "(&(uid=%(user)s)(objectClass=person))"
    assert config["AUTH_LDAP_USER_ATTR_MAP"] == {
        "username": "uid",
        "first_name": "givenName",
        "last_name": "sn",
        "email": "mail",
    }


def test_legacy_attribute_names_and_precedence():
    config = settings(
        USER_ATTR_MAP_UID="account",
        USER_ATTR_MAP_FIRSTNAME="given",
        USER_ATTR_MAP_GIVENNAME="fallback",
        USER_ATTR_MAP_FAMILYNAME="family",
        USER_ATTR_MAP_MAIL="contact",
    )
    assert config["AUTH_LDAP_USER_ATTR_MAP"] == {
        "username": "account",
        "first_name": "given",
        "last_name": "family",
        "email": "contact",
    }
    assert config["AUTH_LDAP_USER_SEARCH"].filterstr == (
        "(&(account=%(user)s)(objectClass=person))"
    )


def test_only_listed_directory_accounts_promoted_once():
    config = settings(
        PROMOTE_USERNAMES_TO_SUPERUSER="root, owner",
        PROMOTE_USERNAMES_TO_STAFF="editor, owner",
    )
    try:
        for name, staff, admin in [
            ("viewer", False, False),
            ("editor", True, False),
            ("owner", True, True),
            ("owner2", False, False),
        ]:
            user = SimpleNamespace(
                ldap_username=name,
                is_staff=False,
                is_superuser=False,
                save=Mock(),
            )
            for _ in range(2):
                populate_user.send(sender=object, user=user, ldap_user=None)
            assert (user.is_staff, user.is_superuser) == (staff, admin)
            assert user.save.call_count == int(staff)
    finally:
        populate_user.disconnect(config["create_user"])
