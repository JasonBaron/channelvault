"""Filesystem rescan recovery with a disposable media tree."""

# flake8: noqa: E402
import os
from unittest.mock import Mock, patch

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from appsettings.src import filesystem as fs

VIDEO = "abcdefghijk"


@pytest.fixture
def scanner(tmp_path):
    channel = tmp_path / "owner"
    channel.mkdir()
    (channel / f"{VIDEO}.mp4").write_bytes(b"original")
    scan = fs.Scanner(task=Mock())
    scan.VIDEOS = str(tmp_path)
    scan.config = {"test": True}
    scan.to_index = {(VIDEO, f"owner/{VIDEO}.mp4")}
    return scan


def test_scan_skips_symlinks_non_media_and_moved_ids(scanner, tmp_path):
    (tmp_path / "owner" / "partial.mp4.part").touch()
    (tmp_path / "alias").symlink_to(
        tmp_path / "owner", target_is_directory=True
    )
    (tmp_path / "unrelated").touch()
    (tmp_path / "owner" / "moved.mp4").touch()
    with patch.object(fs, "IndexPaginate") as catalog:
        catalog.return_value.get_results.return_value = [
            {"youtube_id": "moved", "media_url": "old/moved.mp4"}
        ]
        scanner.scan()
    assert scanner.to_index == {(VIDEO, f"owner/{VIDEO}.mp4")}
    assert scanner.missing == {("moved", "old/moved.mp4")}
    assert scanner.summary() == {"new": 1, "missing": 1}


@pytest.mark.parametrize(
    "local_first,remote_ok,embedded_ok",
    [
        (False, True, False),
        (False, False, True),
        (True, True, True),
        (True, True, False),
    ],
)
def test_rescan_cleans_queue_once_after_metadata_recovery(
    scanner, tmp_path, local_first, remote_ok, embedded_ok
):
    scanner.prefer_local = local_first
    with patch.object(fs, "index_new_video") as remote, patch.object(
        fs, "IndexFromEmbed"
    ) as local, patch.object(fs, "PendingInteract") as queue, patch.object(
        fs, "Comments"
    ) as comments, patch.object(
        fs, "YoutubeVideo"
    ) as video, patch.object(
        fs, "rand_sleep"
    ):
        local.return_value.run_index.return_value = embedded_ok
        if not remote_ok:
            remote.side_effect = ValueError("unavailable")
        scanner.apply()
        queue.assert_called_once_with(youtube_id=VIDEO)
        queue.return_value.delete_item.assert_called_once_with(
            print_error=False
        )
        if local_first and embedded_ok:
            remote.assert_not_called()
        else:
            remote.assert_called_once_with(VIDEO)
        if embedded_ok:
            comments.assert_not_called()
            video.assert_not_called()
        else:
            comments.return_value.build_json.assert_called_once_with(
                upload=True
            )
            video.return_value.embed_metadata.assert_called_once_with()
        if local_first or not remote_ok:
            local.assert_called_once_with(
                str(tmp_path / "owner" / f"{VIDEO}.mp4"),
                use_user_conf=True,
                config=scanner.config,
            )
        else:
            local.assert_not_called()


@pytest.mark.parametrize("ignore", [False, True])
def test_failed_rescan_preserves_pending_item_and_file(
    scanner, tmp_path, ignore
):
    scanner.ignore_error = ignore
    with patch.object(
        fs, "index_new_video", side_effect=ValueError("offline")
    ), patch.object(fs, "IndexFromEmbed") as local, patch.object(
        fs, "PendingInteract"
    ) as queue, patch.object(
        fs, "rand_sleep"
    ):
        local.return_value.run_index.return_value = None
        if ignore:
            scanner.apply()
            failure = scanner.task.send_progress.call_args.kwargs
            assert failure["level"] == "error"
            assert VIDEO in failure["message_lines"][0]
        else:
            with pytest.raises(ValueError) as error:
                scanner.apply()
            assert str(error.value.__cause__) == "offline"
        queue.assert_not_called()
    assert (tmp_path / "owner" / f"{VIDEO}.mp4").read_bytes() == b"original"
