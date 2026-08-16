from decimal import Decimal
from typing import Optional

from django.db import models, transaction
from django.utils import timezone

from apps.fuel.models.truck_fuel_balance import TruckFuelBalance
from apps.fuel.models.truck_fuel_reset_log import TruckFuelResetLog
from apps.fuel.models.truck_fuel_transaction import TruckFuelTransaction


class TruckFuelService:
    """Truck-level fuel balance operations. Matches Thosmamis's
    `TruckFuelService` (`apps/fuel_management/services/truck_fuel_service.py`)."""

    @staticmethod
    @transaction.atomic
    def record_issuance(*, vehicle, liters, fuel_order, truck_assignment=None, reference_code="", notes="", user):
        if liters <= 0:
            raise ValueError("Issuance liters must be greater than zero.")

        TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)
        if not reference_code:
            reference_code = fuel_order.order_number if fuel_order else f"ISS-{timezone.now().strftime('%Y%m%d%H%M%S')}"

        return TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="issuance", liters=liters,
            transaction_date=timezone.now(), fuel_order=fuel_order, truck_assignment=truck_assignment,
            reference_code=reference_code,
            notes=notes or (f"Fuel issued via order {fuel_order.order_number}" if fuel_order else ""),
            created_by=user,
        )

    @staticmethod
    @transaction.atomic
    def record_consumption(
        *, vehicle, liters, truck_assignment=None, odometer_reading=None,
        consumption_location="", reference_code="", notes="", user,
    ):
        if liters <= 0:
            raise ValueError("Consumption liters must be greater than zero.")

        balance, _ = TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)
        if balance.current_liters < liters:
            raise ValueError(f"Insufficient fuel balance. Available: {balance.current_liters}L, Requested: {liters}L")

        if not reference_code:
            reference_code = f"CONS-{timezone.now().strftime('%Y%m%d%H%M%S')}"

        return TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="consumption", liters=liters,
            transaction_date=timezone.now(), truck_assignment=truck_assignment,
            odometer_reading=odometer_reading, consumption_location=consumption_location,
            reference_code=reference_code, notes=notes, created_by=user,
        )

    @staticmethod
    @transaction.atomic
    def record_adjustment(*, vehicle, liters, adjustment_type="MANUAL", truck_assignment=None, reference_code="", notes="", user):
        if not notes:
            raise ValueError("Notes are required for balance adjustments.")

        balance, _ = TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)
        new_balance = balance.current_liters + liters
        if new_balance < 0:
            raise ValueError(f"Adjustment would result in negative balance. Current: {balance.current_liters}L, Adjustment: {liters}L, Result: {new_balance}L")

        if not reference_code:
            reference_code = f"ADJ-{timezone.now().strftime('%Y%m%d%H%M%S')}"

        return TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="adjustment", liters=liters,
            transaction_date=timezone.now(), truck_assignment=truck_assignment,
            reference_code=reference_code, notes=f"[{adjustment_type}] {notes}", created_by=user,
        )

    @staticmethod
    @transaction.atomic
    def reset_fuel_counter(*, vehicle, opening_liters, notes, user):
        if opening_liters < 0:
            raise ValueError("Opening liters cannot be negative.")

        balance, _ = TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)
        now = timezone.now()

        TruckFuelResetLog.objects.create(
            vehicle=vehicle, opening_liters=opening_liters, previous_balance=balance.current_liters,
            reset_at=now, notes=notes or "", created_by=user,
        )

        balance.current_liters = opening_liters
        balance.reset_opening_liters = opening_liters
        balance.reset_at = now
        balance.reset_by = user
        balance.reset_notes = notes or ""
        balance.last_transaction_date = now
        balance.save(update_fields=[
            "current_liters", "reset_opening_liters", "reset_at", "reset_by", "reset_notes",
            "last_transaction_date", "updated_at",
        ])
        return balance

    @staticmethod
    @transaction.atomic
    def record_trip_balance_attribution(*, vehicle, liters, truck_assignment, user, notes=""):
        """Attribute fuel already on the truck to a trip without changing
        the physical balance -- an ISSUANCE row with `fuel_order=None` and
        `affects_balance=False`. Matches Thosmamis's
        `record_trip_balance_attribution()`."""
        if liters <= 0:
            raise ValueError("Attribution liters must be greater than zero.")
        if truck_assignment.vehicle_id != vehicle.id:
            raise ValueError("Truck assignment must belong to the selected vehicle.")

        balance, _ = TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)
        default_notes = notes or f"Trip balance attribution for {truck_assignment.trip.reference}"

        return TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="issuance", liters=liters,
            transaction_date=timezone.now(), fuel_order=None, truck_assignment=truck_assignment,
            affects_balance=False,
            reference_code=f"ATTR-{truck_assignment.trip.reference}-{timezone.now().strftime('%Y%m%d%H%M%S')}",
            notes=default_notes, created_by=user,
        )

    @staticmethod
    @transaction.atomic
    def sync_consumption_checkpoint(checkpoint):
        """Create or update the CONSUMPTION `TruckFuelTransaction` mirroring
        one `FuelConsumptionCheckpoint`, so truck balance and statistics
        include checkpoint-recorded consumption. Called directly from
        `FuelConsumptionCheckpoint.save()` rather than wired through a
        Django signal (Thosmamis uses a `post_save` signal for the same
        effect) -- one fewer moving part for the same behavior."""
        from apps.fuel.models.fuel_consumption_checkpoint import FuelConsumptionCheckpoint

        if not isinstance(checkpoint, FuelConsumptionCheckpoint):
            return None
        if not checkpoint.truck_assignment_id or not checkpoint.truck_assignment.vehicle_id:
            return None

        vehicle = checkpoint.truck_assignment.vehicle
        liters = checkpoint.fuel_consumed_liters or Decimal("0.00")
        TruckFuelBalance.objects.select_for_update().get_or_create(vehicle=vehicle)

        existing = TruckFuelTransaction.objects.filter(consumption_checkpoint=checkpoint).first()
        if existing:
            existing.liters = liters
            existing.transaction_date = checkpoint.checkpoint_date or existing.transaction_date
            existing.save(update_fields=["liters", "transaction_date"])
            TruckFuelBalance.objects.get(vehicle=vehicle).recalculate_balance()
            return existing
        if liters <= 0:
            return None

        return TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="consumption", liters=liters,
            transaction_date=checkpoint.checkpoint_date or timezone.now(),
            truck_assignment=checkpoint.truck_assignment, consumption_checkpoint=checkpoint,
            reference_code=f"CP-{str(checkpoint.id)[:8]}-{timezone.now().strftime('%Y%m%d%H%M%S')}",
            notes=f"Checkpoint: {checkpoint.fuel_checkpoint}" if checkpoint.fuel_checkpoint_id else "Trip checkpoint",
        )

    @staticmethod
    def get_truck_balance(vehicle) -> TruckFuelBalance:
        balance, _ = TruckFuelBalance.objects.get_or_create(vehicle=vehicle)
        return balance

    @staticmethod
    def get_truck_statistics(vehicle) -> dict:
        balance = TruckFuelService.get_truck_balance(vehicle)
        transactions = TruckFuelTransaction.internal.filter(vehicle=vehicle)
        if balance.reset_at:
            transactions = transactions.filter(transaction_date__gte=balance.reset_at)

        total_issued = transactions.filter(transaction_type="issuance").aggregate(total=models.Sum("liters"))["total"] or Decimal("0.00")
        total_consumed = transactions.filter(transaction_type="consumption").aggregate(total=models.Sum("liters"))["total"] or Decimal("0.00")
        total_adjustments = transactions.filter(transaction_type="adjustment").aggregate(total=models.Sum("liters"))["total"] or Decimal("0.00")

        return {
            "current_balance": balance.current_liters,
            "total_issued": total_issued,
            "total_consumed": total_consumed,
            "total_adjustments": total_adjustments,
            "net_fuel": total_issued - total_consumed + total_adjustments,
            "total_transactions": transactions.count(),
            "last_transaction_date": balance.last_transaction_date,
            "reset_at": balance.reset_at,
            "reset_opening_liters": balance.reset_opening_liters,
        }

    @staticmethod
    def get_truck_statement(vehicle, *, date_from=None, date_to=None) -> dict:
        """Bank-statement style history: opening balance (reset baseline),
        then every movement in chronological order with a running balance.
        Matches Thosmamis's `TruckFuelStatementView`."""
        balance = TruckFuelBalance.objects.filter(vehicle=vehicle).first()
        baseline = Decimal("0.00")
        baseline_date = None
        if balance and balance.reset_at:
            baseline = balance.reset_opening_liters or Decimal("0.00")
            baseline_date = balance.reset_at

        txns = TruckFuelTransaction.internal.filter(vehicle=vehicle)
        if baseline_date:
            txns = txns.filter(transaction_date__gte=baseline_date)
        txns = txns.select_related("fuel_order", "truck_assignment__trip").order_by("transaction_date", "created_at")

        running = baseline
        opening = baseline
        rows = []
        totals = {"in": Decimal("0.00"), "out": Decimal("0.00")}

        for t in txns:
            delta = t.liters if t.transaction_type in ("issuance", "adjustment") else -t.liters
            running += delta

            t_date = t.transaction_date.date()
            if date_from and t_date < date_from:
                opening = running
                continue
            if date_to and t_date > date_to:
                continue

            if delta >= 0:
                totals["in"] += delta
            else:
                totals["out"] += -delta

            description = t.get_transaction_type_display()
            if t.fuel_order_id:
                description = f"Issued via order {t.fuel_order.order_number}"
            elif t.transaction_type == "adjustment":
                description = f"Adjustment: {(t.notes or '').strip()[:120]}" if t.notes else "Adjustment"

            rows.append({
                "id": str(t.id), "date": t.transaction_date, "type": t.transaction_type,
                "description": description, "reference_code": t.reference_code,
                "trip_reference": (
                    t.truck_assignment.trip.reference
                    if t.truck_assignment_id and t.truck_assignment.trip_id else None
                ),
                "liters_in": str(delta.quantize(Decimal("0.01"))) if delta >= 0 else None,
                "liters_out": str((-delta).quantize(Decimal("0.01"))) if delta < 0 else None,
                "balance_after": str(running.quantize(Decimal("0.01"))),
            })

        closing = rows[-1]["balance_after"] if rows else str(opening.quantize(Decimal("0.01")))

        return {
            "date_from": date_from, "date_to": date_to,
            "baseline_reset_at": baseline_date,
            "opening_balance": str(opening.quantize(Decimal("0.01"))),
            "total_in": str(totals["in"].quantize(Decimal("0.01"))),
            "total_out": str(totals["out"].quantize(Decimal("0.01"))),
            "closing_balance": closing,
            "current_balance": str(balance.current_liters) if balance else "0.00",
            "rows": rows,
        }
