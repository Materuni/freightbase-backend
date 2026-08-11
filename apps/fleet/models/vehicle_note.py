from django.db import models
from django.utils import timezone
from apps.core.models import TimeStampedModel


class VehicleNote(TimeStampedModel):
    """Append-only log entry about a vehicle (feedback, incident reports,
    driver conduct, general information), independent of the service/
    payment workflow. Matches Thosmamis's live `VehicleNote`
    (`apps/transportation/models/note.py`) — confirmed real, with a genuine
    acknowledge/resolve workflow an earlier, wrong-repo pass at this phase
    assumed didn't exist at all. Multi-vehicle linking (`VehicleNoteItem`)
    and the separate acknowledgment/reply trail (`VehicleNoteAcknowledgment`)
    not ported — secondary conveniences beyond this phase's scope; the core
    create → acknowledge → resolve shape is."""

    CATEGORY = [
        ("information", "General Information"), ("feedback", "Feedback"),
        ("incident", "Incident / Damage"), ("complaint", "Complaint"),
        ("maintenance_alert", "Maintenance Alert"), ("driver_conduct", "Driver Conduct"),
        ("other", "Other"),
    ]
    PRIORITY = [("low", "Low"), ("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")]
    RESOLUTION_STATUS = [("open", "Open"), ("acknowledged", "Acknowledged"), ("resolved", "Resolved")]

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="notes")
    linked_trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="vehicle_notes")

    category = models.CharField(max_length=20, choices=CATEGORY, default="information")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="normal")
    title = models.CharField(max_length=200, blank=True)
    description = models.TextField()

    resolution_status = models.CharField(max_length=20, choices=RESOLUTION_STATUS, default="open")
    resolved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="resolved_vehicle_notes")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)

    created_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="vehicle_notes_created")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["vehicle", "created_at"]),
            models.Index(fields=["category"]),
            models.Index(fields=["resolution_status"]),
        ]

    def __str__(self):
        return f"{self.get_category_display()} note on {self.vehicle.name} ({self.created_at:%Y-%m-%d})"

    def acknowledge(self, user):
        if self.resolution_status != "open":
            raise ValueError(f"Cannot acknowledge a note that is already {self.resolution_status}.")
        self.resolution_status = "acknowledged"
        self.save(update_fields=["resolution_status", "updated_at"])

    def mark_resolved(self, user, resolution_notes=""):
        if self.resolution_status == "resolved":
            raise ValueError("This note has already been resolved.")
        self.resolution_status = "resolved"
        self.resolved_by = user
        self.resolved_at = timezone.now()
        if resolution_notes:
            self.resolution_notes = resolution_notes
        self.save(update_fields=["resolution_status", "resolved_by", "resolved_at", "resolution_notes", "updated_at"])
