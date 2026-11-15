from datetime import date
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import StatusModel
from apps.core.payments import locked_payment, non_negative_charges


class Salary(StatusModel):
    """Employee monthly salary record. Matches Thosmamis's live `Salary`
    (`apps/finance/models/salary.py`) for its core lifecycle.
    `deductions` stays a plain, directly-settable field (not recomputed on
    every save) -- matching Thosmamis's own `Salary.save()`, which doesn't
    call `calculate_deductions()` automatically either. Use
    `recalculate_deductions()` to populate it from active loans/fines/
    advances before approval; `process_payment()` applies the actual
    deduction side effects (LoanPayment/DeductionPayment records, advance
    is_deducted flags) once payment is made."""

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

    def _period(self):
        return self.month or 1, self.year or 2000

    def _active_loans_for_period(self):
        from django.db.models import Q
        from apps.finance.models import Loan

        month, year = self._period()
        return Loan.objects.filter(
            employee=self.employee, payment_status="paid", final_approval_status="final_approval",
        ).exclude(repayment_status="paid").filter(
            Q(start_date__year__lt=year) | Q(start_date__year=year, start_date__month__lte=month)
        )

    def loan_deduction_lines(self):
        """Per-loan breakdown using the same queryset as calculate_deductions()."""
        lines = []
        for loan in self._active_loans_for_period():
            monthly = loan.calculate_monthly_payment()
            remaining = loan.get_remaining_balance()
            deduction = min(monthly, remaining)
            if deduction <= 0:
                continue
            lines.append({
                "loan": loan,
                "monthly_payment": monthly,
                "remaining_balance": remaining,
                "deduction_amount": deduction,
            })
        return lines

    def calculate_deductions(self):
        """Sum this month's automatic deductions from active loans, fines,
        and advances -- read-only, does not create any payment records.
        Ported from Thosmamis's `Salary.calculate_deductions()`
        (salary.py:208-280), including its exact "started on or before this
        salary month/year" gating and the "lesser of monthly payment or
        remaining balance" rule for loans/fines."""
        from django.db.models import Q, Sum

        from apps.finance.models import AdvanceSalaryRequest, Fine

        total = Decimal("0.00")
        month, year = self._period()

        for line in self.loan_deduction_lines():
            total += line["deduction_amount"]

        active_fines = Fine.objects.filter(
            employee=self.employee, payment_status__in=("not_paid", "partially_paid"), deduction_status="active",
        ).filter(
            Q(start_date__year__lt=year) | Q(start_date__year=year, start_date__month__lte=month)
        )
        for fine in active_fines:
            total += min(fine.calculate_monthly_payment(), fine.get_remaining_balance())

        advances = AdvanceSalaryRequest.objects.filter(
            employee=self.employee, payment_status="paid", is_deducted=False, approval_status="approved",
            request_date__year=year, request_date__month=month,
        )
        total += advances.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        return total

    def recalculate_deductions(self):
        """Set `deductions` from calculate_deductions() and save. Explicit,
        caller-invoked -- not run automatically on every save, matching
        Thosmamis exactly (see class docstring)."""
        self.deductions = self.calculate_deductions()
        self.save(update_fields=["deductions", "total_amount", "updated_at"])
        return self

    @classmethod
    def estimate_deductions_for(cls, employee, *, month=None, year=None, base_salary=None):
        """A live loan/fine/advance deduction estimate for `employee`,
        without creating a Salary record -- built on an unsaved instance so
        it reuses `calculate_deductions()` exactly rather than duplicating
        its logic. Defaults to the current month/year.

        Thosmamis's own equivalent (`User.salary_estimate()`,
        accounts/models/user.py:460-499) is a stub in the live reference
        repo -- every loan/fine/advance line is commented out with "will be
        implemented when Finance module is created," so it always returns
        zero deductions regardless of the employee's real loans/fines/
        advances, even though Thosmamis's own Finance module (which this
        method could call into) exists and works elsewhere in the same
        codebase. This is a genuine improvement over the ported behavior,
        not a guess -- Freightbase's Phase B models make the real
        calculation trivial to wire, so it was wired for real instead of
        porting the stub."""
        from datetime import date

        today = date.today()
        estimate_salary = cls(employee=employee, month=month or today.month, year=year or today.year)
        deductions = estimate_salary.calculate_deductions()
        result = {"deductions": deductions}
        if base_salary is None:
            from apps.finance.models import PayrollProfile
            profile = PayrollProfile.objects.filter(employee=employee).first()
            if profile is not None:
                base_salary = profile.base_salary
        if base_salary is not None:
            base_salary = Decimal(str(base_salary))
            result["base_salary"] = base_salary
            result["estimated_net"] = max(base_salary - deductions, Decimal("0.00"))
        return result

    def _apply_payment_deduction_side_effects(self, processed_by):
        """Create the actual LoanPayment/DeductionPayment records and mark
        matching advances deducted -- called once payment is made, mirrors
        Thosmamis's `_apply_payment_deduction_side_effects()`
        (salary.py:482-588) field-for-field, with one deliberate fix: its
        already-recorded guard compares `payment_date__year/month` (today's
        date, when the deduction is actually applied) against the
        *salary's* month/year -- so unless payroll happens to be run in the
        same calendar month it's for, the guard never matches and a second
        call double-deducts. Confirmed by reading Thosmamis's real code, not
        assumed. Fixed here by matching on the salary reference itself
        (`description` for LoanPayment, the direct `salary` FK for
        DeductionPayment) instead of a date range that was never the actual
        de-duplication key."""
        from django.db.models import Q
        from django.utils import timezone

        from apps.finance.models import AdvanceSalaryRequest, DeductionPayment, Fine, Loan, LoanPayment

        month, year = self.month, self.year
        if not month or not year:
            return
        payment_date = timezone.now().date()

        # Lock the employee's loans and fines: two salaries for the same person
        # paid at once queue here, and the second sees the first's deductions
        # in the remaining balance instead of deducting the same instalment twice.
        active_loans = Loan.objects.select_for_update().filter(
            employee=self.employee, payment_status="paid", final_approval_status="final_approval",
        ).exclude(repayment_status="paid").filter(
            Q(start_date__year__lt=year) | Q(start_date__year=year, start_date__month__lte=month)
        ).order_by("pk")
        for loan in active_loans:
            deduction_amount = min(loan.calculate_monthly_payment(), loan.get_remaining_balance())
            if deduction_amount <= 0:
                continue
            description = f"Salary deduction for salary #{self.id}"
            if LoanPayment.objects.filter(loan=loan, description=description).exists():
                continue
            LoanPayment.objects.create(loan=loan, amount=deduction_amount, payment_date=payment_date, description=description)

        active_fines = Fine.objects.select_for_update().filter(
            employee=self.employee, payment_status__in=("not_paid", "partially_paid"), deduction_status="active",
        ).filter(
            Q(start_date__year__lt=year) | Q(start_date__year=year, start_date__month__lte=month)
        ).order_by("pk")
        for fine in active_fines:
            deduction_amount = min(fine.calculate_monthly_payment(), fine.get_remaining_balance())
            if deduction_amount <= 0:
                continue
            description = f"Salary deduction for salary #{self.id}"
            if DeductionPayment.objects.filter(fine=fine, salary=self).exists():
                continue
            DeductionPayment.objects.create(
                fine=fine, employee=self.employee, amount=deduction_amount, payment_date=payment_date,
                salary=self, description=description,
            )

        AdvanceSalaryRequest.objects.filter(
            employee=self.employee, payment_status="paid", is_deducted=False, approval_status="approved",
            request_date__year=year, request_date__month=month,
        ).update(is_deducted=True)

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

    @locked_payment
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

        charges = Decimal("0.00") if payment_method == "cash" else non_negative_charges(transaction_charges)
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
                payment_method=payment_method,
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
            self._apply_payment_deduction_side_effects(processed_by)

        return self

    @locked_payment
    def cancel_payment(self, cancelled_by, reason=""):
        """Reverse payment and credit the branch back, un-mark the matching
        advances' `is_deducted`, and void the LoanPayment/DeductionPayment
        records this payment created (2026-11-15: a cancelled salary must not
        leave the loan or fine showing as repaid)."""
        from apps.branches.models import Branch, BranchTransaction
        from apps.finance.models import AdvanceSalaryRequest, DeductionPayment, LoanPayment

        if self.payment_status != "paid":
            raise ValueError("Salary is not paid, cannot cancel payment.")

        with transaction.atomic():
            # The loan repayments and fine deductions this payment made go with
            # it: the employee was not paid, so nothing was deducted. Voided
            # (soft-deleted, kept for audit), and the loan/fine recomputed.
            # Paying the salary again records them afresh. (Thosmamis kept
            # them, so a cancelled salary still showed the loan as repaid.)
            for lp in LoanPayment.objects.filter(description=f"Salary deduction for salary #{self.id}"):
                lp.void(changed_by=cancelled_by)
            for dp in DeductionPayment.objects.filter(salary=self):
                dp.void(changed_by=cancelled_by)
            if self.month and self.year:
                AdvanceSalaryRequest.objects.filter(
                    employee=self.employee, payment_status="paid", is_deducted=True, approval_status="approved",
                    request_date__year=self.year, request_date__month=self.month,
                ).update(is_deducted=False)

            content_type = ContentType.objects.get_for_model(self)
            original = BranchTransaction.objects.select_for_update().filter(
                source_content_type=content_type, source_object_id=str(self.id),
                is_reversal=False, reversed_by__isnull=True,
            ).first()

            # Only a cash/mobile payment came out of the branch balance, so

            # only its reversal puts money back and gets a balance snapshot.

            before = after = None

            if original and original.transaction_type == "expense":
                locked_branch = Branch.objects.select_for_update().get(pk=original.branch_id)
                before = locked_branch.get_balance_by_currency(original.currency)
                locked_branch.update_balance(original.currency, original.amount, operation="add")
                after = locked_branch.get_balance_by_currency(original.currency)

            if original:
                reversal = BranchTransaction.objects.create(
                    branch_id=original.branch_id, transaction_type="reversal", currency=original.currency,
                    amount=original.amount, payment_method=original.payment_method, is_reversal=True, balance_before=before, balance_after=after, status="Active", current_status="Approved",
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
