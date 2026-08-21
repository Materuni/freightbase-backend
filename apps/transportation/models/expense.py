from datetime import date

from django.db import models

from apps.core.models import StatusModel


class TransportationExpense(StatusModel):
    """A normalized, trip-scoped view of a `cash.CashRequest` disbursement
    -- trip/truck-level expense reporting without duplicating the money
    movement itself (that stays owned by `CashRequest.process_payment()`,
    Module 8). Matches Thosmamis's live `TransportationExpense`, with one
    simplification: `assignment` is a plain caller-set FK, not
    auto-resolved from the cash request. Thosmamis derives it from
    `cash_request.related_object` (a GenericForeignKey covering several
    source types); Freightbase's `CashRequest` has direct `trip`/
    `clearance_file`/`vehicle` FKs instead of one generic relation, so
    there is no assignment reference on the cash request side to derive
    from -- see rules.md.

    `incurred_at`'s default is `date.today` -- Thosmamis's own version
    uses `timezone.now` (a datetime) as a DateField default, which DRF's
    serializer rejects on read-back for a freshly-created, not-yet-
    reloaded instance ("Expected a date, but got a datetime"). Fixed
    here rather than ported as-is; see rules.md."""

    CATEGORY = [("fuel", "Fuel"), ("toll", "Tolls & Road Charges"), ("allowance", "Driver Allowance"),
                ("maintenance", "Maintenance & Repairs"), ("lodging", "Accommodation"),
                ("clearance", "Border & Clearance"), ("misc", "Miscellaneous")]
    OPERATIONAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("paid", "Paid"), ("cancelled", "Cancelled")]

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="expenses")
    assignment = models.ForeignKey(
        "transportation.TruckAssignment", null=True, blank=True, on_delete=models.SET_NULL, related_name="expenses",
    )
    cash_request = models.OneToOneField("cash.CashRequest", on_delete=models.CASCADE, related_name="transportation_expense")
    category = models.CharField(max_length=20, choices=CATEGORY, default="misc")
    operational_status = models.CharField(max_length=15, choices=OPERATIONAL_STATUS, default="pending")
    amount_requested = models.DecimalField(max_digits=14, decimal_places=2)
    amount_approved = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default="TZS")
    incurred_at = models.DateField(
        default=date.today,
        help_text="Date the cost was (or is expected to be) incurred.",
    )
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-incurred_at", "-created_at"]
        indexes = [
            models.Index(fields=["trip", "incurred_at"]),
            models.Index(fields=["operational_status"]),
            models.Index(fields=["category"]),
        ]

    def __str__(self):
        return f"{self.get_category_display()} - {self.currency} {self.amount_requested} ({self.operational_status})"

    def mark_paid(self):
        self.operational_status = "paid"
        self.save(update_fields=["operational_status", "updated_at"])

    def sync_from_cash_request(self):
        """Recompute amount/currency/status snapshots from the linked
        CashRequest -- keeps this reporting view aligned with the actual
        source of truth without re-deriving `assignment`/`trip` (both stay
        whatever the caller set them to; see class docstring)."""
        cash_request = self.cash_request
        self.amount_requested = cash_request.amount_requested
        self.amount_approved = (
            cash_request.amount_approved
            if cash_request.approval_status == "approved"
            else None
        )
        self.currency = cash_request.currency

        if cash_request.status == "suspended":
            self.operational_status = "cancelled"
        elif cash_request.payment_status == "paid":
            self.operational_status = "paid"
        elif cash_request.approval_status == "rejected":
            self.operational_status = "cancelled"
        elif cash_request.approval_status == "approved":
            self.operational_status = "approved"
        else:
            self.operational_status = "pending"

        self.save(update_fields=["amount_requested", "amount_approved", "currency", "operational_status", "updated_at"])
