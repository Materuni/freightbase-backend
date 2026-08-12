from django.db import models
from apps.core.models import StatusModel


class Trip(StatusModel):
    """A transportation trip for a client, assigned to a vehicle/driver."""
    TRIP_STATUS = [("planned", "Planned"), ("in_transit", "In Transit"), ("delivered", "Delivered"),
                   ("returning", "Returning"), ("completed", "Completed"), ("cancelled", "Cancelled")]
    DIRECTION = [("import", "Import"), ("export", "Export"), ("domestic", "Domestic")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    reference = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="trips")
    vehicle = models.ForeignKey("fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    driver = models.ForeignKey("fleet.Driver", null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    origin = models.CharField(max_length=150)
    destination = models.CharField(max_length=150)
    direction = models.CharField(max_length=20, choices=DIRECTION, default="import")
    departure_date = models.DateField(null=True, blank=True)
    expected_return_date = models.DateField(null=True, blank=True)
    actual_return_date = models.DateField(null=True, blank=True)
    trip_status = models.CharField(max_length=20, choices=TRIP_STATUS, default="planned")
    quotation_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    cancellation_reason = models.TextField(blank=True)
    special_instructions = models.TextField(
        blank=True, help_text="Free-text notes, including fuel-completion-gate override reasons (see trip_lifecycle.py).",
    )

    def __str__(self):
        return f"{self.reference} ({self.origin} → {self.destination})"
