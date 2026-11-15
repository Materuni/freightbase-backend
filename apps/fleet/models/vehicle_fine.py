from datetime import date
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from apps.core.models import StatusModel
from apps.core.payments import locked_payment, reverse_branch_payments, non_negative_charges


class VehicleFine(StatusModel):
    """Vehicle traffic fine tracking. Matches Thosmamis's live `VehicleFine`
    (`apps/transportation/models/fine.py`) -- confirmed real, with genuine
    branch-payment integration (`BranchPaymentMixin`), not a hypothetical
    an earlier, wrong-repo pass at this phase assumed didn't exist at all."""

    FINE_STATUS = [("pending", "Pending Payment"), ("paid", "Paid"), ("disputed", "Disputed"), ("waived", "Waived")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="fines")
    fine_date = models.DateField()
    violation_type = models.CharField(max_length=200)
    violation_location = models.CharField(max_length=300, blank=True)
    fine_number = models.CharField(max_length=100, unique=True)
    issuing_authority = models.CharField(max_length=200, blank=True)
    fine_amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    payment_date = models.DateField(null=True, blank=True)
    fine_status = models.CharField(max_length=20, choices=FINE_STATUS, default="pending")
    payment_status = models.CharField(max_length=15, choices=PAYMENT_STATUS, default="not_paid")
    driver_at_time = models.CharField(max_length=200, blank=True)
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="vehicle_fines")
    notes = models.TextField(blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="vehicle_fines")

    class Meta:
        ordering = ["-fine_date", "-created_at"]
        indexes = [
            models.Index(fields=["vehicle", "fine_date"]),
            models.Index(fields=["fine_status"]),
            models.Index(fields=["fine_number"]),
        ]

    def __str__(self):
        return f"{self.vehicle.name} - {self.violation_type} ({self.fine_number})"

    def is_paid(self) -> bool:
        return self.payment_status == "paid"

    def is_pending(self) -> bool:
        return self.fine_status == "pending"

    @locked_payment
    def process_payment(self, *, processed_by, branch, notes=""):
        """Real branch debit -- fines are single lump-sum payments (no
        partial payment tracking in Thosmamis's own model either), matching
        `CashRequest.process_payment()`'s pattern rather than Thosmamis's
        actual mechanism (a generic signal-driven `BranchPaymentMixin`)."""
        from apps.branches.models import Branch, BranchTransaction

        if self.payment_status == "paid":
            raise ValueError("This fine has already been paid.")
        if self.fine_status in ("disputed", "waived"):
            raise ValueError(f"Cannot process payment for a fine that is {self.fine_status}.")

        amount = Decimal(str(self.fine_amount))

        with transaction.atomic():
            locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
            before = locked_branch.get_balance_by_currency(self.currency)
            locked_branch.update_balance(self.currency, amount, operation="subtract")
            after = locked_branch.get_balance_by_currency(self.currency)

            BranchTransaction.objects.create(
                branch=locked_branch,
                transaction_type="expense",
                currency=self.currency,
                amount=amount,
                balance_before=before,
                balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Vehicle fine payment: {self.vehicle.plate_number} — {self.fine_number}" + (f" — {notes}" if notes else ""),
                source_content_type=ContentType.objects.get_for_model(self),
                source_object_id=str(self.id),
                created_by=processed_by,
                decided_by=processed_by,
            )

            self.payment_status = "paid"
            self.fine_status = "paid"
            self.payment_date = self.payment_date or date.today()
            self.branch = locked_branch
            self.save(update_fields=["payment_status", "fine_status", "payment_date", "branch", "updated_at"])

        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Undo a fine payment made by mistake; the fine is pending again."""
        from django.db import transaction
        if self.payment_status != "paid":
            raise ValueError("This fine has not been paid.")
        with transaction.atomic():
            reverse_branch_payments(self, cancelled_by=cancelled_by, reason=reason, label="vehicle fine payment")
            self.payment_status = "not_paid"
            self.fine_status = "pending"
            self.payment_date = None
            self.save(update_fields=["payment_status", "fine_status", "payment_date", "updated_at"])
        return self
