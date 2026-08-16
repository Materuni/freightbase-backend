from django.db import models

from apps.core.models import TimeStampedModel


TRANSFER_TYPE_CHOICES = (
    ("Sent", "Sent"),
    ("Received", "Received"),
    ("Submitted", "Submitted"),
    ("Rejected", "Rejected"),
    ("Reassigned", "Reassigned"),
)


class FileTransfer(TimeStampedModel):
    """Append-only handoff chain between departments/users (Thosmamis parity)."""

    file = models.ForeignKey("clearance.ClearanceFile", on_delete=models.CASCADE, related_name="transfers")
    from_user = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_transfers_sent",
    )
    to_user = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_transfers_received",
    )
    from_department = models.ForeignKey(
        "departments.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_transfers_from",
    )
    to_department = models.ForeignKey(
        "departments.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_transfers_to",
    )
    transfer_type = models.CharField(max_length=20, choices=TRANSFER_TYPE_CHOICES, default="Sent")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.file} {self.transfer_type} → {self.to_user_id}"
