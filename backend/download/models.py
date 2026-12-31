"""Independent of media and queue records so deletions preserve history."""

from django.db import models
from django.utils import timezone


class DownloadWindow(models.Model):
    """A daily window observed by the queue, even when it was empty."""

    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField()
    zone = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["start", "end", "zone"], name="unique_download_window"
            )
        ]


class DownloadAttempt(models.Model):
    """One row per worker attempt. An absent finish is not a failure."""

    window = models.ForeignKey(
        DownloadWindow, on_delete=models.PROTECT, null=True
    )
    provider = models.CharField(max_length=40, default="youtube")
    media_id = models.CharField(max_length=150)
    title = models.CharField(max_length=512)
    channel = models.CharField(max_length=256)
    started = models.DateTimeField(default=timezone.now, db_index=True)
    finished = models.DateTimeField(null=True)
    outcome = models.CharField(max_length=12, default="unfinished")
    reason = models.CharField(max_length=64, blank=True)
    media_size = models.PositiveBigIntegerField(default=0)
    retry = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["provider", "media_id", "-id"]),
            models.Index(fields=["window", "-started"]),
        ]


class DownloadRunState(models.Model):
    """One active worker and ordered requests on the cache volume."""

    state = models.JSONField(default=dict)


class SubscriptionScan(models.Model):
    """Single full subscription scan, independent of the video worker."""

    job = models.CharField(max_length=64)
    phase = models.CharField(max_length=12)
    completed = models.JSONField(default=list)
    added = models.PositiveIntegerField(default=0)
