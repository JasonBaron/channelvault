import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("video", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PlexPlayback",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("video_id", models.CharField(max_length=11)),
                ("plays", models.PositiveIntegerField(default=0)),
                ("offset_ms", models.PositiveBigIntegerField(default=0)),
                ("last_viewed", models.PositiveBigIntegerField(default=0)),
                ("rating", models.CharField(blank=True, max_length=7)),
                ("ignore_vote", models.BooleanField(default=False)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("user", "video_id"), name="unique_plex_playback"
                    )
                ],
            },
        ),
    ]
