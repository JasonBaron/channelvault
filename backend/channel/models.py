"""Independent of the existing Elasticsearch channel overrides."""

from django.db import models


class PolicyBook(models.Model):
    """One revision for the profiles, their links and retention defaults."""

    revision = models.PositiveBigIntegerField(default=0)
    settings = models.JSONField(default=dict)
