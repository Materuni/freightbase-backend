from django.db import models
from django_tenants.models import TenantMixin
from apps.core.models import StatusModel


class Tenant(TenantMixin, StatusModel):
    """A tenant company on the platform — its own isolated Postgres schema.
    Each customer organisation (a clearing/forwarding or transport company)
    gets one. Suspending a non-paying tenant is a status change, not a flag."""

    PLAN_CHOICES = [("starter", "Starter"), ("growth", "Growth"), ("enterprise", "Enterprise")]
    COMPANY_SIZE_CHOICES = [
        ("", "Not specified"),
        ("1-10", "1–10 employees"),
        ("11-25", "11–25 employees"),
        ("26-50", "26–50 employees"),
        ("51-200", "51–200 employees"),
        ("201+", "201+ employees"),
    ]

    name = models.CharField(max_length=255)
    plan = models.CharField(max_length=20, choices=PLAN_CHOICES, default="starter")
    company_size = models.CharField(max_length=10, choices=COMPANY_SIZE_CHOICES, blank=True, default="")
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    schema_status = models.CharField(
        max_length=10,
        choices=[("pending", "Pending"), ("ready", "Ready"), ("failed", "Failed")],
        default="pending",
    )

    auto_create_schema = False
    auto_drop_schema = False

    def __str__(self):
        return self.name
