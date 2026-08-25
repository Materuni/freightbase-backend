from django.db import models

from apps.core.models import TimeStampedModel


class OTPCode(TimeStampedModel):
    """One-time phone verification code for registration onboarding."""

    PURPOSE_CHOICES = [("registration", "Registration")]
    CHANNEL_CHOICES = [("sms", "SMS")]

    phone = models.CharField(max_length=20)
    code_hash = models.CharField(max_length=128)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default="registration")
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default="sms")

    def __str__(self) -> str:
        return f"OTPCode({self.phone}, {self.purpose})"
