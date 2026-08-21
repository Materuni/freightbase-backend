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
    CARGO_TYPE = [("loose", "Loose"), ("container", "Container")]
    CONTAINER_TYPE = [
        ("20ft", "20ft"),
        ("40ft", "40ft"),
        ("20ft_hc", "20ft High Cube"),
        ("40ft_hc", "40ft High Cube"),
    ]

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="truck_assignments")
    vehicle = models.ForeignKey(
        "fleet.Vehicle", on_delete=models.PROTECT, related_name="trip_assignments",
        help_text="Horse/tractor (power unit) for this assignment.",
    )
    trailer = models.ForeignKey(
        "fleet.Vehicle", on_delete=models.PROTECT, null=True, blank=True,
        related_name="trailer_trip_assignments",
        help_text="Optional trailer paired with the horse to form the truck unit.",
    )
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="trip_assignments")
    assignment_status = models.CharField(max_length=20, choices=ASSIGNMENT_STATUS, default="assigned")
    quotation_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cargo_type = models.CharField(max_length=20, choices=CARGO_TYPE, default="loose")
    cargo_weight = models.DecimalField(
        max_digits=10, decimal_places=3, null=True, blank=True,
        help_text="Cargo weight in tonnes (loose cargo).",
    )
    rate_per_tonne = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Rate per tonne for loose cargo quotation calculation.",
    )
    cargo_description = models.TextField(blank=True)
    container_type = models.CharField(max_length=20, choices=CONTAINER_TYPE, blank=True)
    container_number = models.CharField(max_length=50, blank=True)
    special_instructions = models.TextField(blank=True)
    departure_time = models.DateTimeField(null=True, blank=True)
    arrival_time = models.DateTimeField(null=True, blank=True)
    return_time = models.DateTimeField(null=True, blank=True)

    # Non-terminal = still occupying the vehicle/driver in some active way.
    ACTIVE_STATUSES = ("assigned", "in_transit", "delivered")

    class Meta:
        indexes = [
            models.Index(fields=["trip"]),
            models.Index(fields=["vehicle"]),
            models.Index(fields=["trailer"]),
            models.Index(fields=["driver"]),
            models.Index(fields=["assignment_status"]),
        ]

    def __str__(self):
        unit = self.vehicle.plate_number
        if self.trailer_id:
            unit = f"{unit} + {self.trailer.plate_number}"
        return f"{self.trip.reference} - {unit} ({self.driver.full_name})"

    def get_truck_unit_display(self):
        if self.trailer_id:
            return f"{self.vehicle.plate_number} + {self.trailer.plate_number}"
        return self.vehicle.plate_number

    def compute_from_orders_liters(self):
        """ISSUED fuel order liters allocated directly to this assignment.
        No `FuelOrderTruckAllocation` model (Thosmamis has one, for
        multi-truck-per-order splitting) -- every `FuelOrder.truck_assignment`
        here is already a direct single FK, matching Thosmamis's own
        single-truck fallback path exactly; see Module 6's rules.md."""
        from decimal import Decimal

        from apps.fuel.models import FuelOrder

        total = Decimal("0.00")
        for order in FuelOrder.objects.filter(truck_assignment=self, order_status="issued"):
            total += order.liters_issued or order.liters_approved or order.liters_requested or Decimal("0.00")
        return total.quantize(Decimal("0.01"))

    def compute_from_balance_liters(self):
        """Fuel attributed to this trip from truck balance carry-over,
        ledger-only (does not affect the physical balance)."""
        from decimal import Decimal

        from django.db.models import Sum

        from apps.fuel.models import TruckFuelTransaction

        attributed = TruckFuelTransaction.objects.filter(
            truck_assignment=self, transaction_type="issuance", fuel_order__isnull=True, affects_balance=False,
        ).aggregate(s=Sum("liters"))["s"] or Decimal("0.00")
        return attributed.quantize(Decimal("0.01"))

    def compute_carryover_liters_to_attribute(self):
        """Liters on the truck not yet attributed to this trip via orders or
        balance attribution. Idempotent -- returns 0 once fully attributed."""
        from decimal import Decimal

        from apps.fuel.models import TruckFuelBalance

        if not self.vehicle_id:
            return Decimal("0.00")

        balance = TruckFuelBalance.objects.filter(vehicle_id=self.vehicle_id).first()
        current = balance.current_liters if balance else Decimal("0.00")
        orders_on_trip = self.compute_from_orders_liters()
        already_attributed = self.compute_from_balance_liters()
        to_attribute = current - orders_on_trip - already_attributed
        return max(Decimal("0.00"), to_attribute).quantize(Decimal("0.01"))

    def attribute_balance_to_trip(self, user, liters=None, notes=""):
        """Create a trip balance-attribution row for carry-over fuel.
        Returns the created TruckFuelTransaction, or None if there was
        nothing to attribute."""
        from decimal import Decimal

        from apps.fuel.services.truck_fuel_service import TruckFuelService

        amount = Decimal(str(liters)) if liters is not None else self.compute_carryover_liters_to_attribute()
        if amount <= 0:
            return None
        return TruckFuelService.record_trip_balance_attribution(
            vehicle=self.vehicle, liters=amount, truck_assignment=self, user=user, notes=notes,
        )

    def recalculate_balance_attribution(self, user, notes=""):
        """Re-derive carry-over attribution after late checkpoint entry.

        Unlike attribute_balance_to_trip (correct at trip start), this adds
        back consumption already recorded on this assignment:
            carry_over = tank_now + consumed_on_trip − from_orders
        Deletes prior balance-attribution rows and writes one corrected row.
        """
        from decimal import Decimal

        from django.db import transaction as db_transaction
        from django.db.models import Sum

        from apps.fuel.models import TruckFuelBalance, TruckFuelTransaction
        from apps.fuel.services.truck_fuel_service import TruckFuelService

        if not self.vehicle_id:
            return None

        with db_transaction.atomic():
            TruckFuelTransaction.objects.filter(
                truck_assignment=self,
                transaction_type="issuance",
                fuel_order__isnull=True,
                affects_balance=False,
            ).delete()

            balance = TruckFuelBalance.objects.filter(vehicle_id=self.vehicle_id).first()
            current = balance.current_liters if balance else Decimal("0.00")

            consumed_this_trip = (
                TruckFuelTransaction.objects.filter(
                    truck_assignment=self,
                    transaction_type="consumption",
                    affects_balance=True,
                ).aggregate(s=Sum("liters"))["s"] or Decimal("0.00")
            )
            from_orders = self.compute_from_orders_liters()
            amount = (current + consumed_this_trip - from_orders).quantize(Decimal("0.01"))
            if amount <= 0:
                return None

            return TruckFuelService.record_trip_balance_attribution(
                vehicle=self.vehicle,
                liters=amount,
                truck_assignment=self,
                user=user,
                notes=notes or "Recalculated carry-over after late checkpoint entry",
            )

    def get_trip_fuel_liters_summary(self):
        """Trip-scoped fuel summary from orders, balance attribution, and
        checkpoints. Trimmed vs Thosmamis's `get_trip_fuel_liters_summary()`:
        the tank-below-trip-total flag and its size (`reconciliation_gap_liters`)
        are ported, but the full multi-cause diagnostic breakdown
        (negative_balance / consumed_on_other_trip / consumed_outside_checkpoints
        / unlinked_consumption / balance_reset causes) is deliberately not --
        UX-layer diagnostics on top of correct numbers, not core correctness.
        See Module 6's rules.md."""
        from decimal import Decimal

        from django.db.models import Sum

        from apps.fuel.models import FuelConsumptionCheckpoint, TruckFuelBalance

        from_orders = self.compute_from_orders_liters()
        from_balance = self.compute_from_balance_liters()
        total_issued = (from_orders + from_balance).quantize(Decimal("0.01"))

        consumed = (
            FuelConsumptionCheckpoint.objects.filter(truck_assignment=self)
            .aggregate(s=Sum("fuel_consumed_liters"))["s"] or Decimal("0.00")
        ).quantize(Decimal("0.01"))

        remaining_for_trip = max(Decimal("0.00"), total_issued - consumed).quantize(Decimal("0.01"))

        truck_current_q = Decimal("0.00")
        if self.vehicle_id:
            balance_obj = TruckFuelBalance.objects.filter(vehicle_id=self.vehicle_id).first()
            if balance_obj:
                truck_current_q = (balance_obj.current_liters or Decimal("0.00")).quantize(Decimal("0.01"))

        tank_below_trip_total = truck_current_q < remaining_for_trip
        reconciliation_gap = (
            (remaining_for_trip - truck_current_q).quantize(Decimal("0.01")) if tank_below_trip_total else Decimal("0.00")
        )

        return {
            "from_orders_liters": from_orders,
            "from_balance_liters": from_balance,
            "total_issued_liters": total_issued,
            "consumed_liters": consumed,
            "remaining_for_trip_liters": remaining_for_trip,
            "truck_current_liters": truck_current_q,
            "tank_below_trip_total": tank_below_trip_total,
            "reconciliation_gap_liters": reconciliation_gap,
        }
