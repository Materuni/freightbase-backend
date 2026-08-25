from django.db import models
from apps.core.models import TimeStampedModel


class NotificationMessage(TimeStampedModel):
    """Inbox item — separate from per-channel delivery logs."""

    LEVEL_CHOICES = [
        ("info", "Info"), ("success", "Success"), ("warning", "Warning"),
    ]

    recipient = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="notification_messages",
        db_constraint=False,
    )
    notification_type = models.CharField(max_length=30, default="general")
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=500, blank=True)
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES, default="info")
    link = models.CharField(max_length=200, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "read_at"])]

    def __str__(self):
        return self.title
