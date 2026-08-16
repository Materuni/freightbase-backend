from django.db import models
from apps.core.models import StatusModel


class Vehicle(StatusModel):
    """A company vehicle — truck, trailer, pickup. Tenant-scoped."""
    VEHICLE_TYPES = [("truck", "Truck"), ("trailer", "Trailer"), ("fuso", "Fuso"),
                     ("pickup", "Pickup"), ("van", "Van"), ("other", "Other")]
    OPERATIONAL_STATUS = [("available", "Available"), ("assigned", "Assigned"),
                          ("on_trip", "On Trip"), ("maintenance", "Maintenance"),
                          ("out_of_service", "Out of Service")]

    name = models.CharField(max_length=100)
    plate_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES)
    manufacturer = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    capacity_tons = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    operational_status = models.CharField(max_length=20, choices=OPERATIONAL_STATUS, default="available")

    def __str__(self):
        return f"{self.name} ({self.plate_number})"

    def is_available_for_trip(self):
        return self.operational_status == "available" and self.is_active
