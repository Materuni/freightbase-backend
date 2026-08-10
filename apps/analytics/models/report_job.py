from django.db import models
from apps.core.models import TimeStampedModel


class ReportJob(TimeStampedModel):
    """A generated CSV export, tracked as a job so requesting one leaves a
    history — who ran what report, when, and the file to re-download.
    Lives in the shared schema (like billing.Subscription, accounts.
    Membership) with an explicit tenant FK, since every tenant's dashboard
    needs its own report history without its own schema-local table."""

    STATUS_CHOICES = [
        ("pending", "Pending"), ("processing", "Processing"),
        ("completed", "Completed"), ("failed", "Failed"),
    ]

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="report_jobs")
    report_type = models.CharField(max_length=100, help_text="Registry key, e.g. 'transportation.trips'")
    filters_json = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    file = models.FileField(upload_to="reports/%Y/%m/", blank=True, null=True)
    row_count = models.PositiveIntegerField(default=0)
    requested_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="report_jobs")
    error_message = models.TextField(blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.report_type} ({self.status})"
