from datetime import date
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.utils import timezone

from apps.core.models import StatusModel


class FuelOrder(StatusModel):
    """A fuel order/issue for a vehicle -- a real state machine (pending ->
    approved -> issued, reject/cancel available earlier), multi-level
    approval reusing apps.cash.CashSystemConfiguration directly. Matches
    Thosmamis's live `FuelOrder` (`apps/fuel_management/models/fuel_order.py`)
    for its core lifecycle; see rules.md for two deliberate fixes
    (concurrency-safe numbering, a real `rejected` status)."""

    ORDER_SOURCE = [("cargo", "Cargo (Trip)"), ("office", "Office (Vehicles/Generators)"), ("clearance", "Clearance (IT Trucks)")]
    ORDER_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("issued", "Issued"),
                     ("rejected", "Rejected"), ("cancelled", "Cancelled")]
    PAYMENT_TYPE = [("deposit", "From Deposit"), ("credit", "On Credit")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    order_number = models.CharField(max_length=50, unique=True, editable=False)
    order_source = models.CharField(max_length=20, choices=ORDER_SOURCE, default="cargo")

    vehicle = models.ForeignKey("fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")
    truck_assignment = models.ForeignKey(
        "transportation.TruckAssignment", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders",
    )
    clearance_file = models.ForeignKey(
        "clearance.ClearanceFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders",
    )
    office_asset = models.ForeignKey(
        "fuel.OfficeAsset", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders",
        help_text="Office vehicle/generator this order is for (order_source='office').",
    )

    provider = models.ForeignKey("fuel.FuelProvider", on_delete=models.PROTECT, related_name="fuel_orders")
    station = models.ForeignKey("fuel.FuelStation", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")

    liters_requested = models.DecimalField(max_digits=12, decimal_places=2)
    liters_approved = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    liters_issued = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    unit_price = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_type = models.CharField(max_length=20, choices=PAYMENT_TYPE, default="deposit")

    order_status = models.CharField(max_length=20, choices=ORDER_STATUS, default="pending")

    requested_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="fuel_orders_requested")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    issued_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders_issued")
    issued_at = models.DateTimeField(null=True, blank=True)

    notes = models.TextField(blank=True)
    reference_code = models.CharField(max_length=50, blank=True)

    # Snapshotted from CashSystemConfiguration at creation time -- see
    # CashRequest.required_approval_levels' identical reasoning: a tenant
    # reconfiguring approval_levels mid-flight shouldn't retroactively
    # change how many approvals an already-in-progress order needs.
    required_approval_levels = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["trip", "order_status"]),
            models.Index(fields=["truck_assignment", "order_status"]),
            models.Index(fields=["provider", "order_status"]),
        ]

    def __str__(self):
        return f"{self.order_number} - {self.provider.name} ({self.liters_requested}L)"

    @classmethod
    def _next_order_number(cls, year: int) -> str:
        prefix = f"FO-{year}-"
        last = cls.objects.filter(order_number__startswith=prefix).order_by("-order_number").first()
        seq = int(last.order_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        """Concurrency-safe sequential numbering (see rules.md -- Thosmamis's
        own generate_order_number() has no locking). Also recomputes
        total_cost from whichever of liters_issued/liters_requested is
        most current, times unit_price."""
        liters_for_cost = self.liters_issued if self.liters_issued is not None else self.liters_requested
        if liters_for_cost is not None and self.unit_price:
            self.total_cost = (Decimal(str(liters_for_cost)) * Decimal(str(self.unit_price))).quantize(Decimal("0.01"))

        if self._state.adding:
            from apps.cash.models import CashSystemConfiguration
            config = CashSystemConfiguration.get_or_create_default()
            self.required_approval_levels = config.required_levels_for(self.total_cost)

        if not self.order_number:
            year = date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        self.__class__.objects.select_for_update().filter(
                            order_number__startswith=f"FO-{year}-"
                        )[:1]
                        self.order_number = self._next_order_number(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.order_number = ""
            raise IntegrityError("Could not allocate a unique fuel order number after retries.")
        return super().save(*args, **kwargs)

    def next_required_level(self):
        """Which approval level needs a decision next, or None if this
        order isn't awaiting one. Mirrors CashRequest.next_required_level()
        exactly."""
        if self.order_status != "pending":
            return None
        decided = set(self.approvals.values_list("level", flat=True))
        for level in range(1, self.required_approval_levels + 1):
            if level not in decided:
                return level
        return None

    def record_approval_decision(self, *, level, decided_by, status, approved_liters=None, notes=""):
        """Mirrors CashRequest.record_approval_decision() exactly, tracking
        liters instead of an amount. A rejection at any level halts the
        chain immediately and sets order_status='rejected' -- a real,
        distinct status, unlike Thosmamis's own gap (see rules.md)."""
        if level != self.next_required_level():
            raise ValueError(f"Level {level} is not the next required approval level for this order.")

        from .fuel_order_approval import FuelOrderApproval
        FuelOrderApproval.objects.create(
            fuel_order=self, level=level, approver=decided_by, status=status,
            approved_liters=approved_liters, notes=notes,
        )

        if status == "rejected":
            self.order_status = "rejected"
        elif level >= self.required_approval_levels:
            self.order_status = "approved"
            self.liters_approved = approved_liters if approved_liters is not None else self.liters_requested
        else:
            return self

        self.approved_by = decided_by
        self.approved_at = timezone.now()
        self.notes = notes or self.notes
        self.save(update_fields=["order_status", "liters_approved", "approved_by", "approved_at", "notes", "updated_at"])
        return self

    def approve(self, user, *, liters_approved=None, notes=""):
        level = self.next_required_level()
        if level is None:
            raise ValueError("This order is not pending approval.")
        return self.record_approval_decision(level=level, decided_by=user, status="approved", approved_liters=liters_approved, notes=notes)

    def reject(self, user, *, notes=""):
        level = self.next_required_level()
        if level is None:
            raise ValueError("This order is not pending approval.")
        return self.record_approval_decision(level=level, decided_by=user, status="rejected", notes=notes)

    def issue(self, issued_by, *, liters_issued=None, notes=""):
        """Issue a fully-approved order. When a provider financial account
        exists (Phase B), accrues the cost against the provider's cash
        balance (payment_type='deposit') or credit line
        (payment_type='credit') -- matches Thosmamis's
        `FuelOrderService.issue_fuel()` for the cash/credit paths;
        tire/hybrid/branch-auto-fund-bridge logic deliberately not ported
        (see rules.md). Cash/credit accrual is wrapped in the same
        transaction as the order's own state change, so a rejected
        provider-balance check leaves the order untouched. Also records a
        TruckFuelTransaction (Phase C) against whichever vehicle this order
        resolves to, if any -- matches Thosmamis's `issue_fuel()` calling
        `TruckFuelService.record_issuance()`."""
        from apps.fuel.models.settlement_ledger import SettlementLedgerEntry

        if self.order_status != "approved":
            raise ValueError("Fuel order must be approved before it can be issued.")

        final_liters = liters_issued if liters_issued is not None else self.liters_approved
        actual_cost = (Decimal(str(final_liters)) * Decimal(str(self.unit_price))).quantize(Decimal("0.01"))

        with transaction.atomic():
            from apps.fuel.models.provider import FuelProvider

            provider = FuelProvider.objects.select_for_update().get(pk=self.provider_id)

            if self.payment_type == "credit":
                if not provider.allows_credit:
                    raise ValueError(f"Provider {provider.name} does not allow credit.")
                new_owed = provider.cached_amount_owed + actual_cost
                if provider.credit_limit is not None and new_owed > provider.credit_limit:
                    raise ValueError(f"Credit limit exceeded. Limit: {provider.credit_limit}, would owe: {new_owed}")
                before = provider.cached_amount_owed
                provider.cached_amount_owed = new_owed
                provider.save(update_fields=["cached_amount_owed", "updated_at"])
                SettlementLedgerEntry.objects.create(
                    provider=provider, fuel_order=self, entry_type="credit_purchase", medium="cash",
                    amount_currency=actual_cost, currency=self.currency,
                    balance_before=before, balance_after=provider.cached_amount_owed,
                    reference_code=self.order_number,
                    description=f"Fuel order {self.order_number}: {final_liters}L on credit",
                    created_by=issued_by,
                )
            else:
                if provider.cached_cash_balance < actual_cost:
                    raise ValueError(
                        f"Insufficient provider cash balance. Available: {provider.cached_cash_balance}, Required: {actual_cost}"
                    )
                before = provider.cached_cash_balance
                provider.cached_cash_balance = before - actual_cost
                provider.save(update_fields=["cached_cash_balance", "updated_at"])
                SettlementLedgerEntry.objects.create(
                    provider=provider, fuel_order=self, entry_type="withdrawal", medium="cash",
                    amount_currency=actual_cost, currency=self.currency,
                    balance_before=before, balance_after=provider.cached_cash_balance,
                    reference_code=self.order_number,
                    description=f"Fuel order {self.order_number}: {final_liters}L issued",
                    created_by=issued_by,
                )

            self.liters_issued = final_liters
            self.order_status = "issued"
            self.issued_by = issued_by
            self.issued_at = timezone.now()
            if notes:
                self.notes = notes
            self.save()

            vehicle = self.vehicle or (self.truck_assignment.vehicle if self.truck_assignment_id else None)
            if vehicle is not None:
                from apps.fuel.services.truck_fuel_service import TruckFuelService

                TruckFuelService.record_issuance(
                    vehicle=vehicle, liters=final_liters, fuel_order=self,
                    truck_assignment=self.truck_assignment, reference_code=self.order_number,
                    user=issued_by,
                )

        return self

    def cancel(self, cancelled_by, *, reason=""):
        if self.order_status not in ("pending", "approved"):
            raise ValueError(f"A {self.order_status} fuel order cannot be cancelled.")
        self.order_status = "cancelled"
        if reason:
            self.notes = f"{self.notes}\nCancelled: {reason}" if self.notes else f"Cancelled: {reason}"
        self.save(update_fields=["order_status", "notes", "updated_at"])
        return self
