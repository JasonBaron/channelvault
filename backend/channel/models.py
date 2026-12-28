"""Independent of the existing Elasticsearch channel overrides."""

from django.db import models


class PolicyBook(models.Model):
    """One revision for the profiles, their links and retention defaults."""

    revision = models.PositiveBigIntegerField(default=0)
    settings = models.JSONField(default=dict)


class VideoExclusion(models.Model):
    """Intentional removals survive queue, library and channel rebuilds."""

    provider = models.CharField(max_length=32, default="youtube")
    video_id = models.CharField(max_length=64)
    channel_id = models.CharField(max_length=64, db_index=True)
    title = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "video_id"], name="unique_excluded_video"
            )
        ]
