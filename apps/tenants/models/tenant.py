from django.db import models
from django_tenants.models import TenantMixin
from apps.core.models import StatusModel


class Tenant(TenantMixin, StatusModel):
    """A tenant company on the platform — its own isolated Postgres schema.
    Each customer organisation (a clearing/forwarding or transport company)
    gets one. Suspending a non-paying tenant is a status change, not a flag."""

    PLAN_CHOICES = [("starter", "Starter"), ("growth", "Growth"), ("enterprise", "Enterprise")]

    name = models.CharField(max_length=255)
    plan = models.CharField(max_length=20, choices=PLAN_CHOICES, default="starter")
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)

    auto_create_schema = True
    auto_drop_schema = False

    def __str__(self):
        return self.name
