from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class Checkout(TimeStampedModel):
    """One attempt by a workspace to pay online for its subscription.

    Created before the payer leaves for the provider, so every attempt is on
    record (paid, failed, abandoned). Money is only credited when the
    provider confirms it -- see apps.billing.services.payments.confirm_checkout.
    """

    STATUSES = [("pending", "Waiting for payment"), ("paid", "Paid"), ("failed", "Failed"), ("expired", "Expired")]

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="checkouts")
    plan = models.ForeignKey("billing.Plan", on_delete=models.PROTECT, related_name="checkouts")
    months = models.PositiveSmallIntegerField(default=1)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="TZS")
    provider = models.CharField(max_length=30)
    provider_reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending", db_index=True)
    method = models.CharField(max_length=20, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    redirect_url = models.URLField(max_length=500, blank=True)
    instructions = models.CharField(max_length=255, blank=True)
    return_base = models.CharField(max_length=200, blank=True, help_text="Workspace web address the payer returns to")
    provider_data = models.JSONField(default=dict, blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="checkouts_started")
    expires_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    checks = models.PositiveSmallIntegerField(default=0, help_text="Times we asked the provider for its status")
    payment = models.OneToOneField("console.PlatformPayment", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="checkout")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_reference"], condition=~models.Q(provider_reference=""),
                                    name="unique_checkout_provider_reference"),
        ]

    @property
    def return_url(self) -> str:
        """Where a provider should send the payer back to (Billing polls from there)."""
        return f"{self.return_base}/billing/checkout?checkout={self.pk}"

    def __str__(self):
        return f"Checkout {self.provider}:{self.provider_reference or self.pk} {self.status}"


class PaymentEvent(TimeStampedModel):
    """Everything a provider told us, stored as received before acting on it:
    webhooks (verified or not) and status checks. The audit trail for
    disputes -- append-only."""

    SOURCES = [("webhook", "Webhook"), ("status_check", "Status check")]

    provider = models.CharField(max_length=30, db_index=True)
    source = models.CharField(max_length=20, choices=SOURCES)
    event_type = models.CharField(max_length=60, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True, db_index=True)
    verified = models.BooleanField(default=False)
    payload = models.JSONField(default=dict, blank=True)
    headers = models.JSONField(default=dict, blank=True)
    checkout = models.ForeignKey(Checkout, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    outcome = models.CharField(max_length=40, blank=True, help_text="What we did with it")
    error = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider} {self.source} {self.provider_reference} → {self.outcome}"
