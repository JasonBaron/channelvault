"""Keep intentional deletions outside the rebuildable media indexes."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("channel", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="VideoExclusion",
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
                (
                    "provider",
                    models.CharField(default="youtube", max_length=32),
                ),
                ("video_id", models.CharField(max_length=64)),
                ("channel_id", models.CharField(db_index=True, max_length=64)),
                ("title", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("provider", "video_id"),
                        name="unique_excluded_video",
                    )
                ]
            },
        ),
    ]
