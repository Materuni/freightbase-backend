from apps.core.models import StatusModel
from django.db import models


class LoanPayment(StatusModel):
    """A monthly repayment installment against a disbursed Loan -- distinct
    from Loan.process_payment() (the initial disbursement). Matches
    Thosmamis's live `LoanPayment` (`apps/finance/models/loan.py:312-361`).
    Created either manually or by Salary's deduction wiring (Phase B)."""

    loan = models.ForeignKey("finance.Loan", on_delete=models.CASCADE, related_name="loan_payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]

    def __str__(self):
        return f"Payment {self.amount} for loan {self.loan_id} on {self.payment_date}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.loan.update_repayment_status()

    def void(self, changed_by=None):
        """Soft-delete and recompute the loan's repayment status -- same
        pattern as InvoiceLineItem.void()."""
        loan = self.loan
        self.soft_delete(changed_by=changed_by)
        loan.update_repayment_status()
        return loan
