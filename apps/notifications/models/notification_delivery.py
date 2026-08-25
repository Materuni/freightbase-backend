from django.db import models
from apps.core.models import TimeStampedModel


class NotificationDelivery(TimeStampedModel):
    """Per-channel delivery attempt for a NotificationMessage."""

    CHANNEL_CHOICES = [("in_app", "In-app"), ("email", "Email"), ("sms", "SMS")]
    STATUS_CHOICES = [("queued", "Queued"), ("sent", "Sent"), ("failed", "Failed"), ("skipped", "Skipped")]

    message = models.ForeignKey(
        "notifications.NotificationMessage",
        on_delete=models.CASCADE,
        related_name="deliveries",
    )
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="queued")
    error_message = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.message_id} [{self.channel}:{self.status}]"
