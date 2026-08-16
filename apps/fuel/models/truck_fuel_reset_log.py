from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import StatusModel


class TruckFuelResetLog(StatusModel):
    """Immutable audit record for fuel-counter reset-baseline actions.
    Matches Thosmamis's `TruckFuelResetLog` exactly."""

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="fuel_reset_logs")
    opening_liters = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    previous_balance = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    reset_at = models.DateTimeField()
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="truck_fuel_reset_logs_created")

    class Meta:
        ordering = ["-reset_at", "-created_at"]
        indexes = [
            models.Index(fields=["vehicle", "reset_at"]),
        ]

    def __str__(self):
        return f"{self.vehicle.plate_number} reset to {self.opening_liters}L at {self.reset_at}"
