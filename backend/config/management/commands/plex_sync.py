"""Preview or apply a one-way Plex playlist export or playback import."""

from django.core.management.base import BaseCommand, CommandError
from playlist.src.plex import Plex, require, sync_playlist
from playlist.sync import snapshot, visible_playlist
from requests import RequestException
from rest_framework.exceptions import APIException
from stats.src.processing import lock
from video.src.plex_playback import account, pull


class Command(BaseCommand):
    help = "Preview Plex sync. Only --apply makes changes."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--libraries", action="store_true")
        mode.add_argument("--playlist", metavar="ID")
        mode.add_argument("--playback", action="store_true")
        mode.add_argument(
            "--push",
            action="store_true",
            help="Preview Plex playlist pairs. Use --apply to sync.",
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--target", help="Confirm the existing Plex playlist key"
        )
        parser.add_argument("--allow-empty", action="store_true")

    def handle(self, *args, **opts):
        try:
            with lock("plex", False) as acquired:
                require(acquired, "A Plex sync is already running.")
                return self.run_sync(**opts)
        except (
            OSError,
            RequestException,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            APIException,
        ) as exc:
            raise CommandError(
                "Could not verify the source or Plex response. "
                "Check configuration and preview again. "
                f"({type(exc).__name__})"
            ) from None

    def run_sync(self, **opts):
        plex = Plex()
        if opts["libraries"]:
            for row in plex.call("/library/sections").get("Directory", []):
                if row["type"] == "show":
                    self.stdout.write(f"{row['key']}  {row['title']}")
            return
        user = account()
        if opts["push"]:
            from playlist.src.plex_push import push

            require(
                not opts["target"] and not opts["allow_empty"],
                "Use --playlist for individual overrides.",
            )
            return push(plex, user, opts["apply"])
        if opts["playback"]:
            return pull(user, plex.library(), opts["apply"])
        pid = opts["playlist"]
        data = snapshot(visible_playlist(user, pid))
        library = plex.library()
        if opts["apply"]:
            require(
                data == snapshot(visible_playlist(user, pid)),
                "Playlist changed. Preview again.",
            )
        return sync_playlist(
            plex,
            library,
            data,
            opts["target"],
            opts["apply"],
            opts["allow_empty"],
        )
