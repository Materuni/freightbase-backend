from django.db import models
from apps.core.models import TimeStampedModel


class Notification(TimeStampedModel):
    """An in-app notification for one user, scoped to this tenant's schema.
    Read state is a nullable timestamp rather than a boolean so 'unread since'
    is available for free."""

    LEVEL_CHOICES = [
        ("info", "Info"), ("success", "Success"), ("warning", "Warning"),
    ]

    recipient = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=500, blank=True)
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES, default="info")
    # Relative frontend path to deep-link to, e.g. "/team" — left blank for
    # notifications with nothing specific to link to.
    link = models.CharField(max_length=200, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.title
