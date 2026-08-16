from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import StatusModel


class FuelConsumptionCheckpoint(StatusModel):
    """Actual fuel consumption recorded at a route segment for one truck
    assignment. `total_distance`/`fuel_consumed_liters` are computed on
    save from the odometer readings and the segment's ratio (or a
    per-row override). `before_fuel_liters`/`after_fuel_liters` are a
    trip-scoped snapshot frozen the first time consumption is computed for
    this row and never recomputed afterwards -- Thosmamis's own model
    recomputed on every save, which caused drift when a row was edited
    after being created; fixed here from the start (see rules.md)."""

    truck_assignment = models.ForeignKey(
        "transportation.TruckAssignment", on_delete=models.CASCADE, related_name="fuel_consumption_checkpoints",
    )
    fuel_checkpoint = models.ForeignKey("fuel.FuelCheckpoint", on_delete=models.PROTECT, related_name="consumption_records")

    from_odometer_reading = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.00"))])
    to_odometer_reading = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.00"))])
    fuel_ratio_override = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    total_distance = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    fuel_consumed_liters = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    before_fuel_liters = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    after_fuel_liters = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    checkpoint_date = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_consumption_checkpoints_recorded")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["truck_assignment", "created_at"]
        indexes = [
            models.Index(fields=["truck_assignment", "checkpoint_date"]),
            models.Index(fields=["truck_assignment", "created_at"]),
        ]

    def __str__(self):
        return f"{self.truck_assignment_id} @ {self.fuel_checkpoint} — {self.fuel_consumed_liters}L"

    @property
    def effective_fuel_ratio(self):
        if self.fuel_ratio_override:
            return self.fuel_ratio_override
        if self.fuel_checkpoint_id:
            return Decimal(self.fuel_checkpoint.fuel_ratio)
        return None

    def save(self, *args, **kwargs):
        if self.to_odometer_reading is not None and self.from_odometer_reading is not None:
            self.total_distance = (self.to_odometer_reading - self.from_odometer_reading).quantize(Decimal("0.01"))
            if self.total_distance < 0:
                self.total_distance = Decimal("0.00")
            ratio = self.effective_fuel_ratio
            self.fuel_consumed_liters = (self.total_distance * ratio).quantize(Decimal("0.01")) if ratio is not None else Decimal("0.00")
        else:
            self.total_distance = Decimal("0.00")
            self.fuel_consumed_liters = Decimal("0.00")

        self._apply_fuel_snapshot()
        super().save(*args, **kwargs)

        from apps.fuel.services.truck_fuel_service import TruckFuelService

        TruckFuelService.sync_consumption_checkpoint(self)

    def _apply_fuel_snapshot(self):
        """Trip-scoped before/after snapshot, set once and frozen. Manually
        supplied values (verification readings) are never overwritten."""
        from django.db.models import Sum

        if self.fuel_consumed_liters is None or self.fuel_consumed_liters <= 0:
            return
        if not self.truck_assignment_id:
            return

        if self.before_fuel_liters is None:
            assignment = self.truck_assignment
            total_issued = assignment.compute_from_orders_liters() + assignment.compute_from_balance_liters()
            consumed_before = (
                FuelConsumptionCheckpoint.objects.filter(truck_assignment=assignment)
                .exclude(pk=self.pk).aggregate(s=Sum("fuel_consumed_liters"))["s"] or Decimal("0.00")
            )
            self.before_fuel_liters = (total_issued - consumed_before).quantize(Decimal("0.01"))
            self.after_fuel_liters = (self.before_fuel_liters - self.fuel_consumed_liters).quantize(Decimal("0.01"))
        elif self.after_fuel_liters is None:
            self.after_fuel_liters = (self.before_fuel_liters - self.fuel_consumed_liters).quantize(Decimal("0.01"))
