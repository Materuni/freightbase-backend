from django.db import models

from apps.core.models import StatusModel, TimeStampedModel


DEPARTMENT_TYPE_CHOICES = (
    ("Secretary", "Secretary"),
    ("Declaration", "Declaration"),
    ("Operation", "Operation"),
    ("Finance", "Finance"),
)


class ClearanceStatusCatalog(StatusModel):
    """Operational clearance milestones (ASSESSMENT ISSUED, RELEASED, …).

    Matches Thosmamis's ``ClearanceStatusCatalog`` — separate from workflow
    ``file_status`` (Opened, Assigned, Sent, …). Filtered by department_type
    so each lane sees its own status options.
    """

    name = models.CharField(max_length=100)
    department_type = models.CharField(max_length=30, choices=DEPARTMENT_TYPE_CHOICES)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["department_type", "sort_order", "name"]
        unique_together = ("name", "department_type")

    def __str__(self):
        return f"{self.name} ({self.department_type})"


class ClearanceOperationalStatusEvent(TimeStampedModel):
    """Append-only operational status history for a clearance file."""

    file = models.ForeignKey(
        "clearance.ClearanceFile",
        on_delete=models.CASCADE,
        related_name="operational_status_events",
    )
    status = models.ForeignKey(
        ClearanceStatusCatalog,
        on_delete=models.PROTECT,
        related_name="events",
    )
    changed_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    rejection_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.file} -> {self.status.name}"
