from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel


class TruckFuelTransaction(StatusModel):
    """Ledger of fuel movements for one vehicle -- issuance (from a FuelOrder),
    consumption, and manual adjustments. Matches Thosmamis's
    `TruckFuelTransaction` exactly, including `consumption_checkpoint`
    (added once `FuelConsumptionCheckpoint` existed to point at, Phase D)
    and `affects_balance` (lets a trip carry-over attribution row exist on
    the ledger without changing the physical tank balance)."""

    TRANSACTION_TYPE = [("issuance", "Fuel Issuance"), ("consumption", "Fuel Consumption"), ("adjustment", "Balance Adjustment")]

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="fuel_transactions")
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPE)
    liters = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    transaction_date = models.DateTimeField(default=timezone.now)

    fuel_order = models.ForeignKey("fuel.FuelOrder", null=True, blank=True, on_delete=models.SET_NULL, related_name="truck_fuel_transactions")
    truck_assignment = models.ForeignKey("transportation.TruckAssignment", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_transactions")

    consumption_checkpoint = models.OneToOneField(
        "fuel.FuelConsumptionCheckpoint", null=True, blank=True, on_delete=models.SET_NULL, related_name="truck_fuel_transaction",
    )
    affects_balance = models.BooleanField(
        default=True,
        help_text="When False, this row is trip carry-over attribution only and does not change TruckFuelBalance.current_liters.",
    )

    odometer_reading = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.00"))])
    consumption_location = models.CharField(max_length=200, blank=True)

    balance_before = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    reference_code = models.CharField(max_length=50, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="truck_fuel_transactions_created")

    class Meta:
        ordering = ["-transaction_date", "-created_at"]
        indexes = [
            models.Index(fields=["vehicle", "transaction_type", "transaction_date"]),
            models.Index(fields=["fuel_order"]),
            models.Index(fields=["truck_assignment"]),
        ]

    def __str__(self):
        return f"{self.vehicle.plate_number} - {self.transaction_type} - {self.liters}L"

    def save(self, *args, **kwargs):
        """Balance-before/after is computed here, and TruckFuelBalance.current_liters
        is updated as a side effect -- matches Thosmamis's
        `TruckFuelTransaction.save()` exactly. Callers still wrap this in
        their own transaction.atomic() + select_for_update() on the balance
        row (see TruckFuelService) since this method alone isn't
        concurrency-safe under concurrent writers."""
        from .truck_fuel_balance import TruckFuelBalance

        balance, _ = TruckFuelBalance.objects.get_or_create(vehicle=self.vehicle)

        if self.balance_before is None:
            self.balance_before = balance.current_liters

        if not self.affects_balance:
            self.balance_after = self.balance_before
        elif self.transaction_type == "issuance":
            self.balance_after = self.balance_before + self.liters
        elif self.transaction_type == "consumption":
            self.balance_after = self.balance_before - self.liters
        elif self.transaction_type == "adjustment":
            self.balance_after = self.balance_before + self.liters
        else:
            self.balance_after = self.balance_before

        super().save(*args, **kwargs)

        if self.affects_balance:
            balance.current_liters = self.balance_after
            balance.last_transaction_date = self.transaction_date
            balance.save(update_fields=["current_liters", "last_transaction_date", "updated_at"])
