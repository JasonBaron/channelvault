"""
Functionality:
- collect tasks
- handle task callbacks
- handle task notifications
- handle task locking
"""

from uuid import uuid4

from appsettings.src.backup import ElasticBackup
from appsettings.src.filesystem import Scanner
from appsettings.src.manual import ImportFolderScanner
from appsettings.src.reindex import Reindex, ReindexManual, ReindexPopulate
from appsettings.src.updates import update_status
from celery import Task, shared_task
from celery.signals import task_revoked
from channel.src import coverage
from channel.src.index import YoutubeChannel
from common.src.ta_redis import RedisArchivist
from common.src.urlparser import ParsedURLType, Parser
from download.src import scan_pacing, scan_state
from download.src.download_now import DownloadRun
from download.src.queue import PendingList
from download.src.subscriptions import (
    ChannelSubscription,
    SubscriptionHandler,
    SubscriptionScanner,
)
from download.src.thumbnails import ThumbValidator
from download.src.verification import VerificationGate, VerificationRequired
from download.src.yt_dlp_handler import VideoDownloader
from playlist.src import discovery
from task.src.download_window import download_window
from task.src.job_log import record, record_id
from task.src.notify import Notifications
from task.src.task_config import TASK_CONFIG
from task.src.task_manager import TaskManager
from video.src.meta_embed import MetadataEmbed


@task_revoked.connect
def record_revoke(request=None, **kwargs):
    """Terminated workers do not run success or failure callbacks."""
    if request:
        if request.name == "download_pending":
            DownloadRun(request.id).release(cancel=True)
        if request.name == "update_subscribed":
            scan_state.cancel(request.id)
        if request.name == "index_playlists" and request.args:
            discovery.release(request.args[0], request.id)
        record_id(request.id, request.name, "cancelled")


class BaseTask(Task):
    """base class to inherit each class from"""

    # pylint: disable=abstract-method

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """callback for task failure"""
        record(
            self,
            "failed",
            reason=(
                "YouTube verification required"
                if isinstance(exc, VerificationRequired)
                else ""
            ),
        )
        print(f"{task_id} Failed callback")
        message, key = self._build_message(level="error")
        message.update({"messages": [f"Task failed: {exc}"]})
        RedisArchivist().set_message(key, message, expire=20)

    def on_success(self, retval, task_id, args, kwargs):
        """callback task completed"""
        if getattr(self.request, "cv_skipped", False):
            if not getattr(self.request, "cv_gone", False):
                record(self, "skipped")
        elif getattr(self.request, "cv_stopped", False):
            record(self, "cancelled")
        elif getattr(self.request, "cv_paused", False):
            record(self, "paused")
        elif retval == "Queue waiting for YouTube verification.":
            record(self, "blocked")
        elif retval == "Scheduled verification retry cancelled.":
            record(self, "cancelled")
        else:
            record(self, "done")
        print(f"{task_id} success callback")
        message, key = self._build_message()
        self._completion_message(message, retval)
        RedisArchivist().set_message(key, message, expire=5)

    def _completion_message(self, message, retval):
        """A finished task can still mean that no video was saved."""
        summary = "Task completed"
        if self.name == "download_pending":
            if reason := getattr(self.request, "cv_failure", ""):
                summary = "Video not saved · " + reason
                message["level"] = "error"
            elif getattr(self.request, "cv_gone", False):
                summary = "Video no longer pending"
            elif getattr(self.request, "cv_skipped", False):
                summary = "Another download is already running"
            elif getattr(self.request, "cv_stopped", False):
                summary = "Download stopped"
            else:
                summary = retval or "Download run finished"
            message["api_stop"] = False
        if self.name in ("check_reindex", "update_subscribed") and retval:
            summary = retval
        message.update({"messages": [summary]})

    def before_start(self, task_id, args, kwargs):
        """callback before initiating task"""
        record(self, "resume" if self.request.retries else "start")
        print(f"{self.name} create callback")
        message, key = self._build_message()
        message.update({"messages": ["New task received."]})
        RedisArchivist().set_message(key, message)

    def after_return(self, status, retval, task_id, args, kwargs, einfo):
        """callback after task returns"""
        print(f"{task_id} return callback")
        task_title = TASK_CONFIG.get(self.name).get("title")
        Notifications(self.name).send(task_id, task_title)

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        """Keep retries grouped under the original request ID."""
        record(self, "retry")

    def send_progress(
        self,
        message_lines,
        progress=False,
        title=False,
        level="info",
        transfer=None,
    ):
        """send progress message"""
        message, key = self._build_message(level=level)
        message.update(
            {
                "messages": message_lines,
                "progress": progress,
            }
        )
        if transfer:
            message["transfer"] = transfer
        if title:
            message["title"] = title

        RedisArchivist().set_message(key, message)

    def _build_message(self, level="info"):
        """build message dict"""
        task_id = self.request.id
        message = TASK_CONFIG.get(self.name).copy()
        message.update({"level": level, "id": task_id})
        task_result = TaskManager().get_task(task_id)
        if task_result:
            command = task_result.get("command", None)
            message.update({"command": command})

        key = f"message:{message.get('group')}:{task_id.split('-')[0]}"
        return message, key

    def is_stopped(self):
        """check if task is stopped"""
        stopped = TaskManager().is_stopped(self.request.id)
        if stopped:
            self.request.cv_stopped = True
        return stopped


@shared_task(name="update_subscribed", bind=True, base=BaseTask)
def update_subscribed(self, channel_id=None, continuation=False):
    """look for missing videos and add to pending"""
    manager = TaskManager()
    if manager.is_pending(self):
        if continuation:
            scan_state.release_reservation(self.request.id)
        self.request.cv_skipped = True
        print(f"[task][{self.name}] rescan already running")
        self.send_progress(["Rescan already in progress."])
        return None

    if channel_id is not None:
        manager.init(self)
        return _scan_selected(self, [channel_id])

    progress = scan_state.ScanProgress.claim(self.request.id, continuation)
    if not progress:
        self.request.cv_skipped = True
        return "Subscription scan already running or paused."

    try:
        manager.init(self)
        with scan_pacing.subscription_requests(self, progress):
            return _scan_all(self, progress)
    except scan_pacing.ScanStopped:
        scan_state.cancel(self.request.id)
        return "Subscription scan stopped."
    except scan_state.ScanPaused:
        self.request.cv_paused = True
        return "Subscription scan paused."
    except Exception:
        progress.failed()
        raise


def _scan_all(task, progress):
    """Discovery can finish at any hour. Only start transfers in-window."""
    handler = SubscriptionScanner(task=task)
    previous = progress.row.added
    added = previous + handler.scan(progress=progress)
    if getattr(task.request, "cv_stopped", False):
        scan_state.cancel(task.request.id)
        return "Subscription scan stopped."
    progress.finish()
    record(task, "queued", added=added)
    if not added:
        return None
    if handler.auto_start and (download_window() or {}).get("open", True):
        download_pending.delay(auto_only=True)
    return f"Found {added} videos to add to the queue."


@shared_task(
    name="download_pending",
    bind=True,
    base=BaseTask,
    max_retries=3,
    default_retry_delay=10,
)
def download_pending(
    self,
    auto_only=False,
    policy_start=None,
    resume=None,
    single_id=None,
    followups=None,
    recovered=False,
):
    """Use the same worker for scheduled and immediate downloads."""
    run = DownloadRun(self.request.id)
    scope = None
    if single_id is None:
        scope = {"auto_only": auto_only, "policy_start": policy_start}
    if not run.start(
        single_id, followups, resume, scope=scope, recovered=recovered
    ):
        self.request.cv_skipped = True
        self.send_progress(["Download Queue is already running."])
        return None

    # Preserve the checkpoint on process termination (SystemExit or a
    # hard kill). Normal returns, explicit stops and task errors release it.
    try:
        result = _run_downloads(
            self, run, auto_only, policy_start, resume, single_id, recovered
        )
    except Exception:
        run.release()
        raise
    run.release()
    return result


def _drain_requests(task, run, downloader):
    downloaded = 0
    while not task.is_stopped():
        video = run.take(close=True)
        if not video:
            break
        downloaded += downloader.run_followup(video)
    return downloaded


def _run_downloads(
    task, run, auto_only, policy_start, resume, single_id, recovered
):
    gate = VerificationGate.current()
    if resume and not gate:
        return "Scheduled verification retry cancelled."
    if gate and not gate.admit(
        task.request.id, resume, stopped=bool(resume and task.is_stopped())
    ):
        return "Queue waiting for YouTube verification."

    TaskManager().init(task)
    scope = {"auto_only": auto_only, "policy_start": policy_start}
    downloader = VideoDownloader(task=task)
    downloader.immediate = run
    if recovered:
        if single_id is None:
            downloader.resume_candidate = run.interrupted
            record(task, "queue_restored", item=run.interrupted or "")
        else:
            record(task, "restored", item=single_id)
        downloader.recovering = True
    downloaded = failed = 0
    try:
        if single_id is not None:
            scope["single_id"] = single_id
            record(task, "manual", item=single_id)
            downloaded = int(downloader.run_one(single_id))
        else:
            downloader.policy_start = policy_start
            downloaded, failed = downloader.run_queue(auto_only=auto_only)

        # Also cover clicks during post-processing. Closing and testing the
        # FIFO are one operation so a last-second request gets a worker.
        downloaded += _drain_requests(task, run, downloader)
    except VerificationRequired:
        return _verification_retry(
            task, gate, scope, run, downloader.interrupted_id
        )

    if failed and not task.is_stopped():
        task.send_progress(["Videos failed, retry."])
        raise task.retry(args=(), kwargs=scope)
    if downloaded:
        # A missing or failed follow-up does not invalidate earlier saves.
        # The job log still records each individual outcome.
        task.request.cv_skipped = task.request.cv_gone = False
        task.request.cv_failure = ""
        return f"downloaded {downloaded} video(s)."
    return None


def _verification_retry(task, gate, scope, run, interrupted):
    """Keep the same queue or single video on the scheduled retry."""
    current = VerificationGate.current()
    record(task, "verify")
    if not gate or not current or gate.key != current.key:
        raise
    retry_at = current.pause(
        task.request.id,
        not task.is_stopped() and task.request.retries < task.max_retries,
    )
    if retry_at is None:
        raise VerificationRequired(
            "YouTube verification required. Waiting for the next window."
        ) from None
    waiting = run.defer(current.key, retry_at, interrupted)
    if interrupted:
        if "single_id" in scope:
            scope["single_id"] = interrupted
        else:
            waiting.insert(0, interrupted)
    if waiting:
        scope["followups"] = waiting
    note = "YouTube verification required. Queue paused for 30 minutes."
    print(f"[task][{task.name}] {note}")
    task.send_progress([note])
    raise task.retry(
        args=(),
        kwargs={**scope, "resume": current.key},
        countdown=retry_at - current.now,
    )


@shared_task(name="extract_download", bind=True, base=BaseTask)
def extrac_dl(
    self,
    youtube_ids: str | list[ParsedURLType],
    auto_start: bool = False,
    flat: bool = False,
    force: bool = False,
    status: str = "pending",
    immediate: bool = False,
) -> str | None:
    """parse list passed and add to pending"""
    TaskManager().init(self)
    if isinstance(youtube_ids, str):
        to_add = Parser(youtube_ids).parse()
    else:
        to_add = youtube_ids

    pending_handler = PendingList(
        youtube_ids=to_add,
        task=self,
        auto_start=auto_start,
        flat=flat,
        force=force,
    )
    videos_added = pending_handler.parse_url_list(status=status)

    if auto_start:
        download_pending.delay(auto_only=True)

    record(self, "queued", added=videos_added)
    if immediate and videos_added and len(to_add) == 1:
        # Only promote a newly admitted single item. Never start the backlog.
        from download.src.queue_interact import PendingInteract
        from download.views import request_download

        vid = to_add[0]["url"]
        item, code = PendingInteract(vid).get_item()
        if code != 200:
            return "Check Downloads before retrying."
        result = request_download(vid, item)
        return result.data.get("message") or result.data["error"]
    if videos_added:
        return f"added {videos_added} Videos to Queue"

    return None


@shared_task(bind=True, name="check_reindex", base=BaseTask)
def check_reindex(self, data=False, extract_videos=False, scope=None):
    """run the reindex main command"""
    if scope:
        # A narrow request must not drain the shared full-refresh queue.
        return Reindex(task=self).refresh_fields(data["video"][0], scope)
    if data:
        # started from frontend through API
        print(f"[task][{self.name}] reindex {data}")
        self.send_progress(["Add items to the reindex Queue."])
        ReindexManual(extract_videos=extract_videos).extract_data(data)

    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] reindex queue is already running")
        self.send_progress(["Reindex Queue is already running."])
        return

    manager.init(self)
    if not data:
        # started from scheduler
        populate = ReindexPopulate()
        print(f"[task][{self.name}] reindex outdated documents")
        self.send_progress(["Add recent documents to the reindex Queue."])
        record(self, "recent")
        populate.get_interval()
        populate.add_recent()
        self.send_progress(["Add outdated documents to the reindex Queue."])
        record(self, "outdated")
        populate.add_outdated()

    handler = Reindex(task=self)
    handler.reindex_all()

    return handler.build_message()


@shared_task(bind=True, name="manual_import", base=BaseTask)
def manual_import(self, ignore_error, prefer_local):
    """called from settings page, to go through import folder"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] manual import is already running")
        self.send_progress(["Manual import is already running."])
        return

    manager.init(self)
    ImportFolderScanner(
        task=self, ignore_error=ignore_error, prefer_local=prefer_local
    ).scan()


@shared_task(bind=True, name="run_backup", base=BaseTask)
def run_backup(self, reason="auto"):
    """called from settings page, dump backup to zip file"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] backup is already running")
        self.send_progress(["Backup is already running."])
        return

    manager.init(self)
    ElasticBackup(reason=reason, task=self).backup_all_indexes()


@shared_task(bind=True, name="restore_backup", base=BaseTask)
def run_restore_backup(self, filename):
    """called from settings page, dump backup to zip file"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] restore is already running")
        self.send_progress(["Restore is already running."])
        return None

    manager.init(self)

    self.send_progress(["Staging backup for validation"])
    ElasticBackup(task=self).restore(filename)
    print("index restore finished")

    return f"backup restore completed: {filename}"


@shared_task(bind=True, name="rescan_filesystem", base=BaseTask)
def rescan_filesystem(self, ignore_error, prefer_local):
    """check the media folder for mismatches"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] filesystem rescan already running")
        self.send_progress(["Filesystem Rescan is already running."])
        return

    manager.init(self)
    handler = Scanner(
        task=self, ignore_error=ignore_error, prefer_local=prefer_local
    )
    handler.scan()
    handler.apply()
    if not handler.missing:
        thumbnail_check.delay()
    return (
        f"Scan finished. Found {len(handler.to_index)} new videos. "
        f"Kept {len(handler.missing)} missing entries."
    )


@shared_task(bind=True, name="thumbnail_check", base=BaseTask)
def thumbnail_check(self):
    """validate thumbnails"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] thumbnail check is already running")
        self.send_progress(["Thumbnail check is already running."])
        return

    manager.init(self)
    thumbnail = ThumbValidator(task=self)
    thumbnail.validate()
    thumbnail.clean_up()


@shared_task(bind=True, name="resync_metadata", base=BaseTask)
def re_sync_metadata(self):
    """resync metadata to media files"""
    manager = TaskManager()
    if manager.is_pending(self):
        self.request.cv_skipped = True
        print(f"[task][{self.name}] metadata re-embed is already running")
        self.send_progress(["Metadata re-embed is already running."])
        return

    manager.init(self)
    MetadataEmbed(task=self).embed()


@shared_task(bind=True, name="subscribe_to", base=BaseTask)
def subscribe_to(
    self, url_str: str, expected_type: str | bool = False, scan=False
):
    """
    take a list of urls to subscribe to
    optionally validate expected_type channel / playlist
    """
    handler = SubscriptionHandler(url_str, task=self)
    handler.subscribe(expected_type)
    if scan and expected_type == "channel" and handler.channel_ids:
        return _scan_selected(self, handler.channel_ids)
    return None


def _scan_selected(task, ids):
    """Queue only the requested channels."""
    try:
        with scan_pacing.subscription_requests(task):
            added = ChannelSubscription(task=task).find_missing(
                channel_ids=ids
            )
    except scan_pacing.ScanStopped:
        return "Channel scan stopped."
    record(task, "queued", added=added)
    return f"Added {added} videos to the queue."


@shared_task(bind=True, name="channel_inventory", base=BaseTask)
def channel_inventory(self, channel):
    """Compare remote upload IDs with local files without a queue writer."""
    TaskManager().init(self)
    cid = channel["channel_id"]
    record(self, "inventory", item=cid)

    def progress(message):
        self.send_progress([channel["channel_name"], message])

    snapshot = coverage.scan(channel, progress)
    snapshot["job"] = self.request.id
    if coverage.current_job(cid) != self.request.id:
        self.request.cv_skipped = True
        return
    coverage.save(cid, snapshot)
    if snapshot["issues"]:
        record(self, "partial_inventory", item=cid)
    else:
        record(
            self,
            "coverage",
            item=cid,
            current=snapshot["counts"].get("saved", 0),
            total=snapshot["total"],
        )


def request_discovery(channel_id):
    job = str(uuid4())
    owner = discovery.reserve(channel_id, job)
    if owner == job:
        try:
            index_channel_playlists.apply_async(args=[channel_id], task_id=job)
        except Exception:
            discovery.release(channel_id, job)
            raise
    return owner


@shared_task(bind=True, name="index_playlists", base=BaseTask)
def index_channel_playlists(self, channel_id):
    """add all playlists of channel to index"""
    job = self.request.id
    state = discovery.claim(channel_id, job)
    if not state:
        self.request.cv_skipped = True
        return
    try:
        TaskManager().init(self)
        channel = YoutubeChannel(channel_id, task=self)
        channel.index_channel_playlists(state)
    except Exception:
        discovery.release(channel_id, job)
        raise
    discovery.release(channel_id, job)


@shared_task(name="version_check")
def version_check():
    """check for new updates"""
    update_status(refresh=True)
