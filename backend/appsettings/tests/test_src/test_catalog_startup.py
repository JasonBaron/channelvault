"""Regression tests for interrupted catalog upgrades."""

import os
from unittest.mock import patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src.cutover import CatalogReplacement  # noqa: E402
from appsettings.src.index_setup import ElasticIndexWrap  # noqa: E402
from common.src.es_connect import ElasticWrap  # noqa: E402


@pytest.mark.parametrize(
    "result",
    [
        ({"ta_video_v12": {}}, 200),
        ({"error": "unavailable"}, 503),
        ({}, 404),
        ([], 200),
    ],
)
def test_missing_alias_preflight_does_not_modify_catalog(result):
    setup = ElasticIndexWrap()
    setup.index_config = [{"index_name": name} for name in ("config", "video")]
    with (
        patch.object(CatalogReplacement, "exclusive"),
        patch("appsettings.src.index_setup.resolve", return_value=None),
        patch.object(ElasticWrap, "get", side_effect=[({}, 200), result]),
        patch.object(ElasticWrap, "put") as create,
        pytest.raises(ValueError),
    ):
        setup.setup()
    create.assert_not_called()
