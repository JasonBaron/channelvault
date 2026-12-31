"""Keep full metadata scan checkpoints on the cache volume."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("download", "0002_downloadrunstate")]

    operations = [
        migrations.CreateModel(
            name="SubscriptionScan",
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
                ("job", models.CharField(max_length=64)),
                ("phase", models.CharField(max_length=12)),
                ("completed", models.JSONField(default=list)),
                ("added", models.PositiveIntegerField(default=0)),
            ],
        ),
    ]
