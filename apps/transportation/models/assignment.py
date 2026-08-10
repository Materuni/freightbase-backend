from django.db import models
from apps.core.models import TimeStampedModel


class TruckAssignment(TimeStampedModel):
    """One vehicle+driver assigned to a trip. A trip can have multiple truck
    assignments (multi-truck trips); each is tracked through its own status
    independently of the trip's overall status.

    assignment_status is never written directly -- see
    apps.transportation.services.trip_lifecycle, the single choke point for every
    status change on this model (mirrors BranchTransaction's approve/reject
    pattern from Module 1)."""

    ASSIGNMENT_STATUS = [
        ("assigned", "Assigned"),
        ("in_transit", "In Transit"),
        ("delivered", "Delivered"),
        ("returned", "Returned"),
        ("released", "Released"),
        ("cancelled", "Cancelled"),
    ]

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="truck_assignments")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="trip_assignments")
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="trip_assignments")
    assignment_status = models.CharField(max_length=20, choices=ASSIGNMENT_STATUS, default="assigned")
    quotation_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    departure_time = models.DateTimeField(null=True, blank=True)
    arrival_time = models.DateTimeField(null=True, blank=True)
    return_time = models.DateTimeField(null=True, blank=True)

    # Non-terminal = still occupying the vehicle/driver in some active way.
    ACTIVE_STATUSES = ("assigned", "in_transit", "delivered")

    class Meta:
        indexes = [
            models.Index(fields=["trip"]),
            models.Index(fields=["vehicle"]),
            models.Index(fields=["driver"]),
            models.Index(fields=["assignment_status"]),
        ]

    def __str__(self):
        return f"{self.trip.reference} - {self.vehicle.plate_number} ({self.driver.full_name})"
