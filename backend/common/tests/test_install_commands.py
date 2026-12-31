"""Exercise first-run configuration and password recovery."""

# flake8: noqa: E402
import os
import secrets
from io import StringIO
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.core.management import call_command
from django.core.management.base import CommandError
from user.models import Account


@pytest.mark.django_db
def test_password_recovery_is_scoped_to_named_user():
    old = secrets.token_urlsafe(24)
    # URL-safe passwords can start with a dash. End option parsing explicitly.
    new = "-test-" + secrets.token_urlsafe(24)
    admin = Account.objects.create_superuser("operator", old)
    viewer = Account.objects.create_user("viewer", old)
    output = StringIO()
    with pytest.raises(CommandError, match="does not exist") as error:
        call_command("ta_change_password", "--", "missing", new, stdout=output)
    assert new not in str(error.value)
    assert Account.objects.count() == 2
    call_command("ta_change_password", "--", "operator", new, stdout=output)
    admin.refresh_from_db()
    viewer.refresh_from_db()
    assert admin.check_password(new)
    assert not admin.check_password(old)
    assert admin.is_superuser and admin.is_staff
    assert viewer.check_password(old)
    assert not viewer.is_staff
    assert new not in output.getvalue()
    assert old not in output.getvalue()


def test_startup_rejects_removed_variables_and_accepts_current_port(
    monkeypatch,
):
    old = ["HOST_UID", "HOST_GID", "TA_BACKEND_PORT"]
    for key in old:
        monkeypatch.setenv(key, "obsolete-value")
    output = StringIO()
    with patch("config.management.commands.ta_stop_on_error.sleep") as sleep:
        with pytest.raises(CommandError) as error:
            call_command("ta_stop_on_error", stdout=output)
        assert all(key in str(error.value) for key in old)
        assert "obsolete-value" not in output.getvalue()
        sleep.assert_called_once_with(60)
        for key in old:
            monkeypatch.delenv(key)
        monkeypatch.setenv("TA_PORT", "8000")
        call_command("ta_stop_on_error", stdout=output)
        assert "up-to-date" in output.getvalue()
        assert sleep.call_count == 1
