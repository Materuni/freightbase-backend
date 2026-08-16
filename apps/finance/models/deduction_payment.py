from django.db import models

from apps.core.models import StatusModel


class DeductionPayment(StatusModel):
    """A monthly salary-deduction payment against a Fine. Thosmamis's
    `DeductionPayment` (`apps/finance/models/deduction_payment.py`) is a
    GenericForeignKey declared for both Loan and Fine
    (`limit_choices_to={'model__in': ('loan', 'fine')}`), but grepping the
    whole reference repo for every `DeductionPayment(...)` call site shows
    it is only ever created for Fine -- Loan deductions always go through
    the dedicated `LoanPayment` model instead (see salary.py's
    `_apply_payment_deduction_side_effects()`, read in full: the loan
    branch creates a `LoanPayment`, the fine branch creates a
    `DeductionPayment`, never the reverse). A plain FK to Fine is a strict
    simplification of an already Fine-only-in-practice model, not a
    reduction in what's actually built -- see rules.md."""

    fine = models.ForeignKey("finance.Fine", on_delete=models.CASCADE, related_name="deduction_payments")
    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="deduction_payments")
    salary = models.ForeignKey("finance.Salary", null=True, blank=True, on_delete=models.SET_NULL, related_name="deduction_payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        indexes = [models.Index(fields=["fine"])]

    def __str__(self):
        return f"Deduction {self.amount} for {self.employee_id} on {self.payment_date}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.fine.update_payment_status()

    def void(self, changed_by=None):
        fine = self.fine
        self.soft_delete(changed_by=changed_by)
        fine.update_payment_status()
        return fine
