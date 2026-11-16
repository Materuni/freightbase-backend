from django.db import models
from apps.core.models import TimeStampedModel
from .plan import Plan


class Subscription(TimeStampedModel):
    """A tenant's subscription — the single source of truth for what plan
    they're on and whether they've paid. Its own status field captures the
    full lifecycle, so no separate soft-delete axis is needed."""

    STATUS_CHOICES = [
        ("trialing", "Trialing"),
        ("active", "Active"),
        ("past_due", "Past due"),
        ("limited", "Limited (trial expired, unpaid)"),
        ("cancelled", "Cancelled"),
    ]
    PAYMENT_METHOD_CHOICES = [
        ("none", "None yet"),
        ("mobile_money", "Mobile Money"),
        ("bank_transfer", "Bank Transfer"),
        ("card", "Card"),
        ("manual", "Manual / Invoice"),
    ]

    tenant = models.OneToOneField(
        "tenants.Tenant", on_delete=models.CASCADE, related_name="subscription"
    )
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="trialing")
    is_trial = models.BooleanField(default=True)
    trial_started_at = models.DateTimeField(null=True, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default="none")
    last_payment_at = models.DateTimeField(null=True, blank=True)
    last_payment_reference = models.CharField(max_length=100, blank=True)
    # A cheaper plan paid for in advance starts when the current paid period
    # ends, so nobody loses features they already paid for.
    next_plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    next_plan_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_paid(self) -> bool:
        return self.status == "active"

    def __str__(self):
        return f"{self.tenant} — {self.plan.code} ({self.status})"
