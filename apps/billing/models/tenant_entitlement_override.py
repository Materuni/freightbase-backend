from django.db import models
from apps.core.models import TimeStampedModel
from .entitlement import Entitlement


class TenantEntitlementOverride(TimeStampedModel):
    """Per-tenant override — grant or revoke a single feature for one company
    without changing their plan or touching code. The mechanism behind every
    'toggle-eligible' exception (a promo, a sales concession, a temporary
    restriction on a problem account)."""

    tenant = models.ForeignKey(
        "tenants.Tenant", on_delete=models.CASCADE, related_name="entitlement_overrides"
    )
    entitlement = models.ForeignKey(Entitlement, on_delete=models.CASCADE)
    enabled = models.BooleanField()
    note = models.CharField(max_length=255, blank=True, help_text="e.g. 'promo trial', 'sales exception'")

    class Meta:
        unique_together = ("tenant", "entitlement")

    def __str__(self):
        return f"{self.tenant}:{self.entitlement.code}={self.enabled}"
