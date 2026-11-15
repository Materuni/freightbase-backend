from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import StatusModel
from apps.core.payments import locked_payment, reverse_branch_payments, non_negative_charges


class LeaveRequest(StatusModel):
    """Employee leave request with a two-step approve-then-pay workflow
    for paid leave. Matches Thosmamis's live `LeaveRequest`
    (`apps/accounts/models/leave_request.py`), with two deliberate
    changes:

    Placed in `apps.finance`, not `apps.accounts` -- Thosmamis's
    `apps.accounts` holds it alongside `User` since both are one app
    there, but Freightbase's `apps.accounts` is a `SHARED_APPS` entry
    (public schema, needed so login/membership resolve before a tenant is
    known). A per-tenant record referencing a tenant-scoped `Branch`
    cannot live there -- same reasoning `branches.Branch`'s own docstring
    gives for why Branch itself isn't in `apps.accounts`. `apps.finance`
    already holds every other employee-approval-then-branch-payment
    record (`Salary`, `Loan`, `AdvanceSalaryRequest`) and reuses their
    exact patterns, so it's the natural home.

    Added a `currency` field -- Thosmamis's `mark_as_paid()` hardcodes
    `currency = 'TZS'` (`leave_request.py:197`, with its own comment
    "Default currency, can be made dynamic") regardless of what currency
    the paying branch or the amount is actually in. A real gap, not
    ported -- `currency` is a normal field here, matching every other
    money-carrying model in this program."""

    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="leave_requests")
    start_date = models.DateField()
    end_date = models.DateField()
    number_of_days = models.PositiveIntegerField(default=1)
    reason = models.TextField()

    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")

    approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_requests_approved")
    approval_timestamp = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_payments_processed")
    paid_at = models.DateTimeField(null=True, blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="leave_requests")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["employee", "status"])]

    def __str__(self):
        return f"{self.employee_id} - {self.start_date} to {self.end_date}"

    def save(self, *args, **kwargs):
        if self.start_date and self.end_date:
            self.number_of_days = (self.end_date - self.start_date).days + 1
        super().save(*args, **kwargs)

    def check_no_overlap(self):
        """Raise if this employee already has an approved, active leave
        request overlapping these dates. Called explicitly by the
        serializer/view before creation -- Freightbase doesn't rely on
        Django's `full_clean()`/`clean()` being invoked automatically the
        way Thosmamis's admin/DRF-with-clean() setup does."""
        if not (self.employee_id and self.start_date and self.end_date):
            return
        overlapping = LeaveRequest.internal.filter(
            employee_id=self.employee_id, approval_status="approved",
            start_date__lte=self.end_date, end_date__gte=self.start_date,
        ).exclude(pk=self.pk)
        if overlapping.exists():
            raise ValueError("This employee already has an approved leave request for overlapping dates.")

    def is_approved(self):
        return self.approval_status == "approved"

    def is_paid(self):
        return self.payment_status == "paid"

    def is_currently_on_leave(self):
        today = timezone.now().date()
        return self.start_date <= today <= self.end_date

    def approve(self, approved_by, notes=""):
        if self.approval_status != "pending":
            raise ValueError(f"Leave request is already {self.approval_status}.")
        self.approval_status = "approved"
        self.approved_by = approved_by
        self.approval_timestamp = timezone.now()
        self.save(update_fields=["approval_status", "approved_by", "approval_timestamp", "updated_at"])
        return self

    def reject(self, rejected_by, reason):
        if not reason:
            raise ValueError("A reason is required to reject a leave request.")
        if self.approval_status != "pending":
            raise ValueError(f"Leave request is already {self.approval_status}.")
        self.approval_status = "rejected"
        self.approved_by = rejected_by
        self.approval_timestamp = timezone.now()
        self.rejection_reason = reason
        self.save(update_fields=["approval_status", "approved_by", "approval_timestamp", "rejection_reason", "updated_at"])
        return self

    @locked_payment
    def process_payment(self, *, processed_by, branch, payment_method="cash", notes=""):
        """Mark approved leave as paid. Debits a real branch balance only
        if `amount` is positive -- matches Thosmamis's own
        `if self.amount > 0 and self.branch:` guard (unpaid leave has
        nothing to disburse). Real branch debit via `select_for_update`/
        `BranchTransaction`, matching `Salary`/`Loan`'s established
        pattern rather than Thosmamis's signal-driven `BranchPaymentMixin`."""
        from apps.branches.models import Branch, BranchTransaction

        if not self.is_approved():
            raise ValueError("Leave request must be approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("Leave request has already been paid.")

        with transaction.atomic():
            if self.amount > 0:
                # Cash and mobile come out of the branch till; bank/cheque are
                # recorded outside it (they used to debit the till too).
                till = payment_method in ("cash", "mobile")
                locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
                before = after = None
                if till:
                    if not locked_branch.has_sufficient_balance(self.currency, self.amount):
                        available = locked_branch.get_balance_by_currency(self.currency)
                        raise ValueError(
                            f"Insufficient funds. Required: {self.currency} {self.amount}, Available: {self.currency} {available}"
                        )
                    before = locked_branch.get_balance_by_currency(self.currency)
                    locked_branch.update_balance(self.currency, self.amount, operation="subtract")
                    after = locked_branch.get_balance_by_currency(self.currency)

                BranchTransaction.objects.create(
                    branch=locked_branch, transaction_type="expense" if till else "external_payment",
                    currency=self.currency, amount=self.amount, payment_method=payment_method,
                    balance_before=before, balance_after=after, status="Active", current_status="Approved",
                    description=f"Leave payment: employee #{self.employee_id}" + (f" - {notes}" if notes else ""),
                    source_content_type=ContentType.objects.get_for_model(self), source_object_id=str(self.id),
                    created_by=processed_by, decided_by=processed_by,
                )
                self.branch = locked_branch

            self.payment_method = payment_method
            self.payment_status = "paid"
            self.paid_by = processed_by
            self.paid_at = timezone.now()
            self.save()

        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Undo a leave payout made by mistake; the leave stays approved."""
        from django.db import transaction
        if self.payment_status != "paid":
            raise ValueError("This leave has not been paid.")
        with transaction.atomic():
            reverse_branch_payments(self, cancelled_by=cancelled_by, reason=reason, label="leave payment")
            self.payment_status = "not_paid"
            self.paid_by = None
            self.paid_at = None
            self.save()
        return self
