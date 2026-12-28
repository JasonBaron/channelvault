"""Personal playlist display preferences, independent of discovery."""

from django.conf import settings
from django.db import models


class HiddenPlaylist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    kind = models.CharField(max_length=8)
    target = models.CharField(max_length=200)
    label = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "kind", "target"),
                name="unique_hidden_playlist",
            )
        ]


class PlaylistResume(models.Model):
    """One private playback bookmark per account and playlist."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    playlist_id = models.CharField(max_length=200)
    bookmark = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "playlist_id"), name="unique_playlist_resume"
            )
        ]
