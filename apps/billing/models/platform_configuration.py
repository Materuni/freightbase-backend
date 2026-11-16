import uuid
from django.db import models
from apps.core.models import TimeStampedModel


class PlatformConfiguration(TimeStampedModel):
    """Single-row global billing settings — the Plan Configuration Console's
    platform-wide defaults."""

    trial_duration_days = models.PositiveSmallIntegerField(default=14)
    bank_instructions = models.TextField(
        blank=True, help_text="Shown on workspaces' Billing page: how to pay by bank transfer / mobile money")

    class Meta:
        verbose_name = "Platform configuration"
        verbose_name_plural = "Platform configuration"

    def __str__(self):
        return "Platform configuration"

    @staticmethod
    def _singleton_pk():
        return uuid.UUID("00000000-0000-0000-0000-000000000001")

    @classmethod
    def get_solo(cls) -> "PlatformConfiguration":
        obj, _ = cls.objects.get_or_create(pk=cls._singleton_pk())
        return obj
