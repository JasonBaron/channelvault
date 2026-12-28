"""Account preferences survive reindexing and media replacement."""

from django.conf import settings
from django.db import models


class VideoRating(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    video_id = models.CharField(max_length=11)
    rating = models.CharField(
        max_length=7, choices=[("like", "Like"), ("dislike", "Dislike")]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "video_id"), name="unique_video_rating"
            )
        ]


class PlexPlayback(models.Model):
    """Latest observation, never an increment or a retention signal."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    video_id = models.CharField(max_length=11)
    plays = models.PositiveIntegerField(default=0)
    offset_ms = models.PositiveBigIntegerField(default=0)
    last_viewed = models.PositiveBigIntegerField(default=0)
    rating = models.CharField(max_length=7, blank=True)
    ignore_vote = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "video_id"), name="unique_plex_playback"
            )
        ]


class PlaybackHistory(models.Model):
    """Latest local play, including entries hidden from Continue watching."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    video_id = models.CharField(max_length=11)
    playlist_id = models.CharField(max_length=200, blank=True)
    last_played = models.DateTimeField(null=True)
    position = models.FloatField()
    finished = models.BooleanField(default=False)
    dismissed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "video_id"), name="unique_playback_history"
            )
        ]
