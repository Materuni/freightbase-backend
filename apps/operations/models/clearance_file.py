from django.db import models
from apps.core.models import StatusModel


class ClearanceFile(StatusModel):
    """A customs clearance job for a client (import/export file). Tenant-scoped."""
    FILE_TYPES = [("import", "Import"), ("export", "Export"), ("exbond", "Ex-bond"),
                  ("transit", "Transit"), ("bond", "Bond")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    PRIORITY = [("standard", "Standard"), ("high", "High"), ("urgent", "Urgent")]
    FILE_STATUS = [("opened", "Opened"), ("assigned", "Assigned"), ("submitted", "Submitted"),
                   ("pending", "Pending"), ("under_finance", "Under Finance"), ("closed", "Closed")]

    file_number = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="clearance_files")
    file_type = models.CharField(max_length=20, choices=FILE_TYPES)
    bl_number = models.CharField(max_length=100, blank=True, help_text="Bill of lading number")
    origin = models.CharField(max_length=150, blank=True)
    destination = models.CharField(max_length=150, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    priority = models.CharField(max_length=20, choices=PRIORITY, default="standard")
    file_status = models.CharField(max_length=20, choices=FILE_STATUS, default="opened")
    opened_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.file_number
