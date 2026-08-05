from django.db import models
from apps.core.models import StatusModel


class BondExtension(StatusModel):
    """A request to extend how long cargo can stay under bond before it must
    be ex-bonded or re-exported."""

    EXTENSION_STATUS = [
        ("pending", "Pending"), ("approved", "Approved"),
        ("rejected", "Rejected"), ("expired", "Expired"),
    ]

    inbond_file = models.ForeignKey("bond.InBondFile", on_delete=models.CASCADE, related_name="extensions")
    extension_number = models.PositiveIntegerField()
    period_start = models.DateField()
    period_end = models.DateField()
    extension_status = models.CharField(max_length=10, choices=EXTENSION_STATUS, default="pending")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Extension {self.extension_number} for {self.inbond_file.reference_number}"
