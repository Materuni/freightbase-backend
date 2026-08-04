from django.db import models
from apps.core.models import StatusModel, TimeStampedModel
from .plan import Plan


class Entitlement(StatusModel):
    """A toggle-able platform feature, e.g. 'advanced_reporting', 'api_access'.
    New features register a code here; nothing about which plan gets them is
    hardcoded — that's PlanEntitlement, editable without a deploy."""

    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class PlanEntitlement(TimeStampedModel):
    """Default entitlement bundle for a plan."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="plan_entitlements")
    entitlement = models.ForeignKey(Entitlement, on_delete=models.CASCADE)
    enabled_by_default = models.BooleanField(default=True)

    class Meta:
        unique_together = ("plan", "entitlement")

    def __str__(self):
        return f"{self.plan.code}:{self.entitlement.code}={self.enabled_by_default}"
