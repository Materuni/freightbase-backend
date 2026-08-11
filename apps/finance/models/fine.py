from decimal import Decimal

from django.db import models

from apps.core.models import StatusModel
from apps.finance.models.loan import _add_months


class Fine(StatusModel):
    """An HR/disciplinary fine against an employee, paid off via monthly
    salary deductions -- distinct from `fleet.VehicleFine` (a different
    domain: traffic/vehicle violations, paid directly, not via payroll).
    Matches Thosmamis's live `Fine` (`apps/finance/models/fine.py`, read in
    full). No manual "pay" action -- Thosmamis's own `FinePaymentView` is a
    placeholder that always responds "fines are automatically deducted
    from salary, no manual payment required" (fine_views.py:138-145);
    confirmed real, not a gap, and not ported as an action."""

    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    DEDUCTION_STATUS = [("active", "Active"), ("paused", "Paused"), ("cancelled", "Cancelled")]

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="fines")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    start_date = models.DateField()
    fine_term_months = models.PositiveIntegerField(default=1)
    end_date = models.DateField(null=True, blank=True)
    description = models.TextField()

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    deduction_status = models.CharField(max_length=20, choices=DEDUCTION_STATUS, default="active")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["employee", "status"])]

    def __str__(self):
        return f"{self.employee_id} - Fine {self.amount} {self.currency}"

    def save(self, *args, **kwargs):
        if self.start_date and self.fine_term_months and not self.end_date:
            self.end_date = _add_months(self.start_date, self.fine_term_months)
        super().save(*args, **kwargs)

    def calculate_monthly_payment(self):
        if not self.fine_term_months:
            return Decimal("0.00")
        return self.amount / Decimal(str(self.fine_term_months))

    def get_remaining_balance(self):
        from django.db.models import Sum

        total_paid = self.deduction_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        return max(self.amount - total_paid, Decimal("0.00"))

    def update_payment_status(self):
        total_paid = self.amount - self.get_remaining_balance()
        if total_paid >= self.amount:
            self.payment_status = "paid"
        elif total_paid > Decimal("0.00"):
            self.payment_status = "partially_paid"
        else:
            self.payment_status = "not_paid"
        self.save(update_fields=["payment_status", "updated_at"])

    def set_deduction_status(self, new_status):
        """Pause/resume/cancel monthly deduction participation. Matches
        Thosmamis's FineStatusUpdateView guard: a paid fine can only be
        moved to 'cancelled', never paused/resumed (fine_views.py:124-128)."""
        if self.payment_status == "paid" and new_status != "cancelled":
            raise ValueError("Paid fines can only be marked as cancelled.")
        self.deduction_status = new_status
        self.save(update_fields=["deduction_status", "updated_at"])
