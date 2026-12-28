"""Persist Download now independently of Redis and Celery results."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("download", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="DownloadRunState",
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
                ("state", models.JSONField(default=dict)),
            ],
        ),
    ]
