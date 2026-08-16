from decimal import Decimal

from django.db import models

from apps.core.models import StatusModel


class TruckFuelBalance(StatusModel):
    """Persistent, cached fuel balance for one vehicle, carried across trips.
    Matches Thosmamis's `TruckFuelBalance` (`apps/fuel_management/models/truck_fuel_balance.py`):
    no MinValueValidator on current_liters -- a manual consumption/adjustment
    is rejected by TruckFuelService before it would go negative, but
    checkpoint-driven consumption (Phase D) is allowed to push it below
    zero, surfaced for reconciliation rather than clamped."""

    vehicle = models.OneToOneField("fleet.Vehicle", on_delete=models.CASCADE, related_name="fuel_balance")

    current_liters = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    reset_opening_liters = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    reset_at = models.DateTimeField(null=True, blank=True)
    reset_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="truck_fuel_resets")
    reset_notes = models.TextField(blank=True)

    last_transaction_date = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["vehicle", "current_liters"]),
        ]

    def __str__(self):
        return f"{self.vehicle.plate_number} - {self.current_liters}L"

    def recalculate_balance(self):
        """Rebuild current_liters from the transaction ledger, from the reset
        baseline forward if one exists. Matches Thosmamis's
        `TruckFuelBalance.recalculate_balance()` exactly."""
        from .truck_fuel_transaction import TruckFuelTransaction

        transactions = TruckFuelTransaction.objects.filter(vehicle=self.vehicle)
        balance = self.reset_opening_liters or Decimal("0.00")
        if self.reset_at:
            transactions = transactions.filter(transaction_date__gte=self.reset_at)

        last_date = None
        for txn in transactions.order_by("transaction_date", "created_at"):
            if not txn.affects_balance:
                continue
            if txn.transaction_type == "issuance":
                balance += txn.liters
            elif txn.transaction_type == "consumption":
                balance -= txn.liters
            elif txn.transaction_type == "adjustment":
                balance += txn.liters
            last_date = txn.transaction_date

        self.current_liters = balance
        if last_date is not None:
            self.last_transaction_date = last_date
        self.save(update_fields=["current_liters", "last_transaction_date", "updated_at"])
        return balance
