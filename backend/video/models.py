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
