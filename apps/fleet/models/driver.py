from django.db import models
from apps.core.models import StatusModel


class Driver(StatusModel):
    """A driver employed by the tenant company."""
    DRIVER_STATUS = [("available", "Available"), ("assigned", "Assigned"), ("on_trip", "On Trip")]

    full_name = models.CharField(max_length=150)
    license_number = models.CharField(max_length=50, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    assigned_vehicle = models.ForeignKey(
        "fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="drivers")
    driver_status = models.CharField(max_length=20, choices=DRIVER_STATUS, default="available")

    def __str__(self):
        return self.full_name

    def is_available_for_trip(self):
        return self.driver_status == "available" and self.is_active
