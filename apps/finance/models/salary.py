from datetime import date
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import StatusModel


class Salary(StatusModel):
    """Employee monthly salary record. Matches Thosmamis's live `Salary`
    (`apps/finance/models/salary.py`) for its core lifecycle. Phase A only:
    `deductions` is a plain manually-entered amount -- no automatic
    loan/fine/advance linkage yet, since those models don't exist until
    Phase B. See rules.md."""

    MONTH = [
        (1, "January"), (2, "February"), (3, "March"), (4, "April"),
        (5, "May"), (6, "June"), (7, "July"), (8, "August"),
        (9, "September"), (10, "October"), (11, "November"), (12, "December"),
    ]
    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="salaries")
    month = models.PositiveSmallIntegerField(choices=MONTH)
    year = models.PositiveIntegerField()

    base_salary = models.DecimalField(max_digits=14, decimal_places=2)
    deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bonuses = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")

    approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="salaries_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="salaries_paid")
    paid_at = models.DateTimeField(null=True, blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="salaries")
    transaction_charges = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reference_number = models.CharField(max_length=100, blank=True)
    payment_notes = models.TextField(blank=True)
    bulk_payment_batch = models.ForeignKey(
        "finance.SalaryBulkPaymentBatch", null=True, blank=True, on_delete=models.SET_NULL, related_name="salaries",
    )

    class Meta:
        ordering = ["-year", "-month", "-created_at"]
        unique_together = ["employee", "month", "year"]
        indexes = [
            models.Index(fields=["employee", "year", "month"]),
            models.Index(fields=["month", "year"]),
        ]

    def __str__(self):
        return f"{self.employee_id} - {self.get_month_display()} {self.year} - {self.total_amount} {self.currency}"

    def save(self, *args, **kwargs):
        self.total_amount = self.calculate_total_amount()
        super().save(*args, **kwargs)

    def calculate_total_amount(self):
        return max(self.base_salary - self.deductions + self.bonuses, Decimal("0.00"))

    def get_total_payment_amount(self):
        """Total to debit from the branch: total_amount + transaction_charges."""
        return (self.total_amount or Decimal("0.00")) + (self.transaction_charges or Decimal("0.00"))

    def is_approved(self):
        return self.approval_status == "approved"

    def approve(self, approved_by, notes=""):
        if self.approval_status == "approved":
            raise ValueError("Salary has already been approved.")
        if self.approval_status == "rejected":
            raise ValueError("Rejected salaries cannot be approved. Create a new salary record instead.")
        self.approval_status = "approved"
        self.approved_by = approved_by
        self.approved_at = timezone.now()
        self.approval_notes = notes or self.approval_notes
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "approval_notes", "updated_at"])
        return self

    def reject(self, rejected_by, notes=""):
        if self.approval_status == "rejected":
            raise ValueError("Salary has already been rejected.")
        if self.payment_status == "paid":
            raise ValueError("Cannot reject a salary that has already been paid.")
        self.approval_status = "rejected"
        self.approved_by = rejected_by
        self.approved_at = timezone.now()
        self.approval_notes = notes
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "approval_notes", "updated_at"])
        return self

    def process_payment(self, *, processed_by, branch, payment_method="bank", transaction_charges=None,
                         reference_number="", notes=""):
        """Real branch debit -- matches VehicleFine.process_payment()'s
        established pattern (Module 4 Phase B) rather than Thosmamis's own
        BranchPaymentMixin signal. Caller supplies `branch` explicitly:
        Freightbase's User has no get_primary_branch() equivalent to
        Thosmamis's, see rules.md."""
        from apps.branches.models import Branch, BranchTransaction

        if not self.is_approved():
            raise ValueError("Salary must be approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("Salary has already been paid.")

        charges = Decimal("0.00") if payment_method == "cash" else (
            Decimal(str(transaction_charges)) if transaction_charges is not None else Decimal("0.00")
        )
        total_payment_amount = (self.total_amount or Decimal("0.00")) + charges

        with transaction.atomic():
            locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)

            debits_branch_cash = payment_method in ("cash", "mobile")
            if debits_branch_cash and not locked_branch.has_sufficient_balance(self.currency, total_payment_amount):
                available = locked_branch.get_balance_by_currency(self.currency)
                raise ValueError(
                    f"Insufficient funds. Required: {self.currency} {total_payment_amount}, "
                    f"Available: {self.currency} {available}"
                )

            before = locked_branch.get_balance_by_currency(self.currency)
            if debits_branch_cash:
                locked_branch.update_balance(self.currency, total_payment_amount, operation="subtract")
            after = locked_branch.get_balance_by_currency(self.currency)

            BranchTransaction.objects.create(
                branch=locked_branch,
                transaction_type="expense" if debits_branch_cash else "external_payment",
                currency=self.currency,
                amount=total_payment_amount,
                balance_before=before,
                balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Salary payment: employee #{self.employee_id} - {self.get_month_display()} {self.year}" + (f" - {notes}" if notes else ""),
                source_content_type=ContentType.objects.get_for_model(self),
                source_object_id=str(self.id),
                created_by=processed_by,
                decided_by=processed_by,
            )

            self.transaction_charges = charges
            self.branch = locked_branch
            self.payment_method = payment_method
            self.payment_notes = notes
            self.reference_number = reference_number
            self.payment_status = "paid"
            self.paid_by = processed_by
            self.paid_at = timezone.now()
            self.save()

        return self

    def cancel_payment(self, cancelled_by, reason=""):
        """Reverse payment and credit the branch back."""
        from apps.branches.models import Branch, BranchTransaction

        if self.payment_status != "paid":
            raise ValueError("Salary is not paid, cannot cancel payment.")

        with transaction.atomic():
            content_type = ContentType.objects.get_for_model(self)
            original = BranchTransaction.objects.select_for_update().filter(
                source_content_type=content_type, source_object_id=str(self.id),
                is_reversal=False, reversed_by__isnull=True,
            ).first()

            if original and original.transaction_type == "expense":
                locked_branch = Branch.objects.select_for_update().get(pk=original.branch_id)
                locked_branch.update_balance(original.currency, original.amount, operation="add")

            if original:
                reversal = BranchTransaction.objects.create(
                    branch_id=original.branch_id, transaction_type="reversal", currency=original.currency,
                    amount=original.amount, is_reversal=True, status="Active", current_status="Approved",
                    description=f"Reversed salary payment: {reason or 'Payment cancelled'}",
                    source_content_type=content_type, source_object_id=str(self.id),
                    created_by=cancelled_by, decided_by=cancelled_by,
                )
                original.reversed_by = reversal
                original.save(update_fields=["reversed_by"])

            self.payment_status = "not_paid"
            self.paid_by = None
            self.paid_at = None
            self.transaction_charges = Decimal("0.00")
            self.payment_notes = reason or "Payment cancelled"
            self.save()

        return self
