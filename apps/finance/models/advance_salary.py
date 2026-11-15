from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel
from apps.core.payments import locked_payment, reverse_branch_payments


class AdvanceSalaryRequest(StatusModel):
    """An employee's request for an advance against their salary, deducted
    in the month it's issued. Matches Thosmamis's live
    `AdvanceSalaryRequest` (`apps/finance/models/advance_salary.py`).
    Approval is Management-only (Freightbase's Owner/Admin, the closest
    analogue to Thosmamis's MD). Unlike Thosmamis, which checks
    `approved_by_user.is_md()` inside the model itself, `approve()`/
    `reject()` here only enforce workflow state (already-decided guards) --
    the role check is the view's job via `apps.finance.permissions.
    is_management`, matching Salary.approve()/VehicleFine.process_payment()'s
    established split in this codebase rather than Thosmamis's own layering."""

    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="advance_requests")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    request_date = models.DateField()
    description = models.TextField()

    approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="advances_approved")
    approval_comment = models.TextField(blank=True)
    approval_timestamp = models.DateTimeField(null=True, blank=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")
    is_deducted = models.BooleanField(default=False, help_text="Whether this advance has been deducted from a salary run.")
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="advances_processed")
    paid_at = models.DateTimeField(null=True, blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="advance_requests")

    class Meta:
        ordering = ["-request_date", "-created_at"]
        indexes = [models.Index(fields=["employee", "status"])]

    def __str__(self):
        return f"{self.employee_id} - Advance {self.amount} {self.currency} - {self.request_date}"

    def is_approved(self):
        return self.approval_status == "approved"

    def approve(self, approved_by, comment=""):
        if self.approval_status != "pending":
            raise ValueError(f"Advance request is already {self.approval_status}.")
        self.approval_status = "approved"
        self.approved_by = approved_by
        self.approval_comment = comment
        self.approval_timestamp = timezone.now()
        self.save()

    def reject(self, rejected_by, reason):
        if self.approval_status != "pending":
            raise ValueError(f"Advance request is already {self.approval_status}.")
        self.approval_status = "rejected"
        self.approved_by = rejected_by
        self.approval_comment = reason
        self.approval_timestamp = timezone.now()
        self.save()

    @locked_payment
    def mark_as_paid(self, paid_by, branch=None, payment_method=None):
        """Pay the advance out. Recorded on the branch like every other payout
        (Thosmamis only flipped the flag, so cash advances left the till with
        nothing behind them): cash/mobile debit the branch balance under a row
        lock, bank/cheque are recorded outside the till. A cash or mobile advance
        needs the branch it is paid from."""
        from django.contrib.contenttypes.models import ContentType
        from django.db import transaction
        from apps.branches.models import Branch, BranchTransaction

        if self.approval_status != "approved":
            raise ValueError("Advance must be approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("Advance has already been marked as paid.")
        method = (payment_method or self.payment_method or "bank").lower()
        till = method in ("cash", "mobile")
        if till and branch is None:
            raise ValueError("Choose the branch the cash advance is paid from.")

        with transaction.atomic():
            if branch is not None:
                before = after = None
                if till:
                    locked = Branch.objects.select_for_update().get(pk=branch.pk)
                    before = locked.get_balance_by_currency(self.currency)
                    locked.update_balance(self.currency, self.amount, operation="subtract")
                    after = locked.get_balance_by_currency(self.currency)
                    branch = locked
                BranchTransaction.objects.create(
                    branch=branch, transaction_type="expense" if till else "external_payment",
                    currency=self.currency, amount=self.amount, payment_method=method,
                    balance_before=before, balance_after=after, status="Active", current_status="Approved",
                    description=f"Salary advance: employee #{self.employee_id}",
                    source_content_type=ContentType.objects.get_for_model(self), source_object_id=str(self.id),
                    created_by=paid_by, decided_by=paid_by,
                )
                self.branch = branch
            self.payment_status = "paid"
            self.payment_method = method
            self.paid_by = paid_by
            self.paid_at = timezone.now()
            self.save()
        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Undo an advance paid by mistake. Refused once a salary has deducted
        it -- cancel that salary payment first."""
        from django.db import transaction
        if self.payment_status != "paid":
            raise ValueError("This advance has not been paid.")
        if self.is_deducted:
            raise ValueError("A salary has already deducted this advance. Cancel that salary payment first.")
        with transaction.atomic():
            reverse_branch_payments(self, cancelled_by=cancelled_by, reason=reason, label="salary advance")
            self.payment_status = "not_paid"
            self.paid_by = None
            self.paid_at = None
            self.save()
        return self
