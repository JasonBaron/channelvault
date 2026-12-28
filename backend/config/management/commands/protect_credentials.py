"""Preview or explicitly protect existing integration credentials."""

from common.src.credentials import (
    PREFIX,
    SLOTS,
    CredentialError,
    ensure_key,
    reveal,
    seal,
)
from common.src.ta_redis import RedisArchivist
from django.core.management.base import BaseCommand, CommandError
from redis.exceptions import WatchError
from task.src.notify import notification_document, save_notifications, slot


class Command(BaseCommand):
    help = "Count legacy secrets. Use --apply after backing up your key."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--apply", action="store_true")
        group.add_argument("--init-key", action="store_true")

    def handle(self, *args, **options):
        if options.get("init_key"):
            try:
                ensure_key()
            except CredentialError as error:
                raise CommandError(str(error)) from None
            return "Credential key ready. Back it up separately."
        return self.convert(options["apply"])

    def convert(self, apply):
        redis = RedisArchivist()
        try:
            with redis.conn.pipeline() as pipe:
                pipe.watch(*(redis.NAME_SPACE + k for k in SLOTS))
                old = pending_redis(pipe, redis.NAME_SPACE)
                doc = notification_document()
                groups = doc.get("_source", {})
                urls = pending_urls(groups)
                self.stdout.write(
                    f"Legacy entries: {len(old)} in Redis, "
                    f"{len(urls)} notification URLs."
                )
                if not apply:
                    return "Preview only."
                for task, index in urls:
                    entries = groups[task]
                    entries[index] = seal(slot(task), entries[index])
                if old:
                    pipe.multi()
                    for name, (key, value) in old.items():
                        pipe.set(name, seal(key, value), keepttl=True)
                    pipe.execute()
                    redis.bg_save()
                if urls:
                    save_notifications(doc)
        except WatchError:
            raise CommandError("Credentials changed. Preview again.") from None
        except Exception as exc:
            raise CommandError(
                f"Stopped ({type(exc).__name__}). "
                "Check the key and preview again."
            ) from None
        return "Applied. Run the preview again to confirm."


def legacy(slot_name, value):
    """Validate existing ciphertext before changing any record."""
    if not isinstance(value, str) or not reveal(slot_name, value):
        raise CredentialError("Invalid credential.")
    return not value.startswith(PREFIX)


def pending_urls(groups):
    return [
        (task, index)
        for task, entries in groups.items()
        for index, url in enumerate(entries)
        if legacy(slot(task), url)
    ]


def pending_redis(pipe, namespace):
    old = {}
    for key in SLOTS:
        name = namespace + key
        value = pipe.get(name)
        if value and legacy(key, value):
            old[name] = (key, value)
    return old
