"""The Platform console's own records. Public schema only: they describe the
platform's customers (workspaces), never anything inside a workspace."""
from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class PlatformAuditLog(TimeStampedModel):
    """Every action taken in the console: who did what, to which workspace,
    and the details. Append-only; nothing in the console edits or deletes it."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                              related_name="platform_actions")
    actor_role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=50, db_index=True)
    tenant = models.ForeignKey("tenants.Tenant", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="platform_actions")
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} by {self.actor_id} ({self.created_at:%Y-%m-%d %H:%M})"


class PlatformPayment(TimeStampedModel):
    """Money a workspace paid the platform for its subscription.

    Recorded by hand today (bank transfer); built so an online provider can
    write the same rows later: `provider` says where it came from and
    `provider_reference` holds the provider's transaction id, unique per
    provider so a repeated webhook cannot record the same payment twice.
    """

    METHODS = [
        ("bank_transfer", "Bank transfer"),
        ("mobile_money", "Mobile money"),
        ("card", "Card"),
        ("cash", "Cash"),
        ("other", "Other"),
    ]
    STATUSES = [("confirmed", "Confirmed"), ("void", "Voided")]

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="platform_payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="TZS")
    method = models.CharField(max_length=20, choices=METHODS, default="bank_transfer")
    reference = models.CharField(max_length=120, blank=True, help_text="Bank reference or receipt number")
    paid_on = models.DateField()
    months = models.PositiveSmallIntegerField(default=1, help_text="Subscription months this payment covers")
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    provider = models.CharField(max_length=30, default="manual",
                                help_text="manual, or the online provider's name (apps.integrations.payments)")
    provider_reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="confirmed")
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="platform_payments_recorded")

    class Meta:
        ordering = ["-paid_on", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_reference"],
                condition=~models.Q(provider_reference=""),
                name="unique_platform_payment_provider_reference",
            ),
        ]

    def __str__(self):
        return f"{self.tenant_id} {self.currency} {self.amount} on {self.paid_on}"


class PlatformInvite(TimeStampedModel):
    """An invitation to join the console team with a role. The email carries
    a link (token) and a 6-digit code; only their hashes are stored, so a
    leaked database row can't be used to accept. One live invite per email."""

    email = models.EmailField(db_index=True)
    name = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=20)
    token_hash = models.CharField(max_length=64, unique=True)
    code_hash = models.CharField(max_length=64)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="platform_invites_sent")
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="platform_invites_accepted")
    revoked_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0, help_text="Wrong codes entered")

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_open(self) -> bool:
        from django.utils import timezone
        return not self.accepted_at and not self.revoked_at and self.expires_at > timezone.now() and self.attempts < 5

    def __str__(self):
        return f"Invite {self.email} as {self.role}"
