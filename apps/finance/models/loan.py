import calendar
from datetime import date
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import StatusModel
from apps.core.payments import locked_payment, reverse_branch_payments, non_negative_charges


def _add_months(source_date, months):
    """Add `months` to a date, clamping the day to the target month's
    length. Avoids adding python-dateutil as a direct dependency for the
    one thing Thosmamis's relativedelta is used for here (loan.py:196-198
    reference behavior)."""
    month_index = source_date.month - 1 + months
    year = source_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(source_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class Loan(StatusModel):
    """Employee loan with a 4-stage approval workflow: guarantor -> HOD ->
    accountant -> management. Matches Thosmamis's live `Loan`
    (`apps/finance/models/loan.py`, read in full against thosmamis_backend).
    The guarantor stage is a per-instance FK authorization check
    (`loan.guarantor == request.user`), not a role-permission class -- see
    rules.md and apps/finance/permissions.py."""

    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    FINAL_APPROVAL_STATUS = [("pending", "Pending"), ("final_approval", "Final Approval"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    REPAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    LEVELS = ("guarantor", "hod", "accountant", "management")

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="loans")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    start_date = models.DateField()
    loan_term_months = models.PositiveIntegerField(default=1)
    end_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)

    guarantor_approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    guarantor = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="guaranteed_loans")
    guarantor_comment = models.TextField(blank=True)
    guarantor_approval_timestamp = models.DateTimeField(null=True, blank=True)

    hod_approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    hod_approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_approved_as_hod")
    hod_comment = models.TextField(blank=True)
    hod_approval_timestamp = models.DateTimeField(null=True, blank=True)

    accountant_approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    accountant_approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_approved_as_accountant")
    accountant_comment = models.TextField(blank=True)
    accountant_approval_timestamp = models.DateTimeField(null=True, blank=True)

    final_approval_status = models.CharField(max_length=20, choices=FINAL_APPROVAL_STATUS, default="pending")
    management_approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_approved_as_management")
    management_comment = models.TextField(blank=True)
    management_approval_timestamp = models.DateTimeField(null=True, blank=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")
    repayment_status = models.CharField(max_length=20, choices=REPAYMENT_STATUS, default="not_paid")
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_disbursed")
    paid_at = models.DateTimeField(null=True, blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="loans")
    reference_number = models.CharField(max_length=100, blank=True)
    payment_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["employee", "status"])]

    def __str__(self):
        return f"{self.employee_id} - {self.amount} {self.currency}"

    def save(self, *args, **kwargs):
        if self.start_date and self.loan_term_months and not self.end_date:
            self.end_date = _add_months(self.start_date, self.loan_term_months)
        super().save(*args, **kwargs)

    def calculate_monthly_payment(self):
        if not self.loan_term_months:
            return Decimal("0.00")
        return self.amount / Decimal(str(self.loan_term_months))

    def get_remaining_balance(self):
        from django.db.models import Sum

        total_paid = self.loan_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        return max(self.amount - total_paid, Decimal("0.00"))

    def update_repayment_status(self):
        """Recompute repayment_status from loan_payments. Only meaningful
        once the loan has been disbursed -- matches Thosmamis's guard
        exactly (loan.py:223-250)."""
        from django.db.models import Sum

        if self.payment_status != "paid":
            return

        total_paid = self.loan_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        if total_paid >= self.amount:
            self.repayment_status = "paid"
        elif total_paid > Decimal("0.00"):
            self.repayment_status = "partially_paid"
        else:
            self.repayment_status = "not_paid"
        self.save(update_fields=["repayment_status", "updated_at"])

    def is_fully_approved(self):
        return (
            self.guarantor_approval_status == "approved"
            and self.hod_approval_status == "approved"
            and self.accountant_approval_status == "approved"
            and self.final_approval_status == "final_approval"
        )

    def approve_at_level(self, *, level, action, user, comment=""):
        """Single choke point for the 4-stage approval chain's *workflow*
        rules: strict sequencing (a later level cannot be decided before
        every earlier level is approved), already-decided guards, and the
        guarantor-identity check (a pure data comparison, not a role
        lookup). Ported from Thosmamis's LoanApprovalSerializer.save()
        (loan_serializers.py:305-423).

        Deliberately does NOT check whether `user` holds the HOD/
        Accountant/Management role for levels other than guarantor --
        that's the view's job (apps.finance.permissions.is_hod/
        is_accountant/is_management), matching this codebase's established
        split (Salary.approve(), VehicleFine.process_payment(), etc. also
        trust their caller has already authorized the action). Only the
        guarantor check lives here, because it's an object-level identity
        comparison the model already has everything it needs for, not a
        Membership/tenant lookup."""
        if level not in self.LEVELS:
            raise ValueError(f"Unknown approval level: {level}")
        if action not in ("approve", "reject"):
            raise ValueError(f"Unknown action: {action}")
        if action == "reject" and not comment:
            raise ValueError("Comment is required when rejecting a loan.")

        new_status = "approved" if action == "approve" else "rejected"
        now = timezone.now()

        if level == "guarantor":
            if not self.guarantor_id:
                raise ValueError("Loan does not have a guarantor assigned.")
            if self.guarantor_id != user.id:
                raise PermissionError("Only the assigned guarantor can approve at this level.")
            if self.guarantor_approval_status != "pending":
                raise ValueError(f"Guarantor approval is already {self.guarantor_approval_status}.")
            self.guarantor_approval_status = new_status
            self.guarantor_comment = comment
            self.guarantor_approval_timestamp = now

        elif level == "hod":
            if self.employee_id == user.id and not getattr(user, "is_platform_admin", False):
                raise PermissionError("You cannot approve your own loan request.")
            if self.guarantor_approval_status == "pending":
                raise ValueError("Guarantor approval must be completed before HOD approval.")
            if self.guarantor_approval_status == "rejected":
                raise ValueError("Cannot approve: guarantor has rejected the loan.")
            if self.hod_approval_status != "pending":
                raise ValueError(f"HOD approval is already {self.hod_approval_status}.")
            self.hod_approval_status = new_status
            self.hod_approved_by = user
            self.hod_comment = comment
            self.hod_approval_timestamp = now

        elif level == "accountant":
            if self.employee_id == user.id and not getattr(user, "is_platform_admin", False):
                raise PermissionError("You cannot approve your own loan request.")
            if self.guarantor_approval_status != "approved":
                raise ValueError("Guarantor approval must be completed before Accountant approval.")
            if self.hod_approval_status == "pending":
                raise ValueError("HOD approval must be completed before Accountant approval.")
            if self.hod_approval_status == "rejected":
                raise ValueError("Cannot approve: HOD has rejected the loan.")
            if self.accountant_approval_status != "pending":
                raise ValueError(f"Accountant approval is already {self.accountant_approval_status}.")
            self.accountant_approval_status = new_status
            self.accountant_approved_by = user
            self.accountant_comment = comment
            self.accountant_approval_timestamp = now

        elif level == "management":
            if self.guarantor_approval_status != "approved":
                raise ValueError("Guarantor approval must be completed before Management approval.")
            if self.hod_approval_status != "approved":
                raise ValueError("HOD approval must be completed before Management approval.")
            if self.accountant_approval_status == "pending":
                raise ValueError("Accountant approval must be completed before Management approval.")
            if self.accountant_approval_status == "rejected":
                raise ValueError("Cannot approve: Accountant has rejected the loan.")
            if self.final_approval_status != "pending":
                raise ValueError(f"Management approval is already {self.final_approval_status}.")
            self.final_approval_status = "final_approval" if action == "approve" else "rejected"
            self.management_approved_by = user
            self.management_comment = comment
            self.management_approval_timestamp = now

        self.save()
        return self

    @locked_payment
    def process_payment(self, *, processed_by, branch, payment_method="cash", reference_number="", notes=""):
        """Disburse a fully-approved loan -- real branch debit, matching
        Salary.process_payment()'s pattern. Not ported: a cancel_payment()
        counterpart -- Thosmamis has no loan-disbursement-cancellation
        feature visible anywhere in loan.py/loan_views.py, confirmed by
        reading both in full, not assumed absent."""
        from apps.branches.models import Branch, BranchTransaction

        if not self.is_fully_approved():
            raise ValueError("Loan must be fully approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("Loan has already been paid.")

        amount = self.amount

        with transaction.atomic():
            locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)

            # Cash and mobile money come out of the branch till, the same rule as
            # cash requests and salaries; bank/cheque settle outside it.
            debits_branch_cash = payment_method in ("cash", "mobile")
            if debits_branch_cash and not locked_branch.has_sufficient_balance(self.currency, amount):
                available = locked_branch.get_balance_by_currency(self.currency)
                raise ValueError(
                    f"Insufficient funds. Required: {self.currency} {amount}, Available: {self.currency} {available}"
                )

            before = locked_branch.get_balance_by_currency(self.currency)
            if debits_branch_cash:
                locked_branch.update_balance(self.currency, amount, operation="subtract")
            after = locked_branch.get_balance_by_currency(self.currency)

            BranchTransaction.objects.create(
                branch=locked_branch,
                transaction_type="expense" if debits_branch_cash else "external_payment",
                currency=self.currency,
                amount=amount,
                payment_method=payment_method,
                balance_before=before,
                balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Loan disbursement: employee #{self.employee_id}" + (f" - {notes}" if notes else ""),
                source_content_type=ContentType.objects.get_for_model(self),
                source_object_id=str(self.id),
                created_by=processed_by,
                decided_by=processed_by,
            )

            self.payment_method = payment_method
            self.branch = locked_branch
            self.payment_status = "paid"
            self.repayment_status = "not_paid"
            self.paid_by = processed_by
            self.paid_at = timezone.now()
            self.reference_number = reference_number
            self.payment_notes = notes
            self.save()

        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Undo a disbursement made by mistake: the branch gets the money back
        (cash/mobile) and the loan returns to approved-but-unpaid. Refused once
        repayments are recorded -- cancel the salary payments that made them
        first, so the loan's history stays true."""
        from django.db import transaction
        if self.payment_status != "paid":
            raise ValueError("This loan has not been disbursed.")
        if self.loan_payments.exists():
            raise ValueError("Repayments are recorded against this loan. Cancel the salary payments that made them first.")
        with transaction.atomic():
            reverse_branch_payments(self, cancelled_by=cancelled_by, reason=reason, label="loan disbursement")
            self.payment_status = "not_paid"
            self.paid_by = None
            self.paid_at = None
            self.payment_notes = f"Disbursement cancelled: {reason.strip()}"
            self.save()
        return self
