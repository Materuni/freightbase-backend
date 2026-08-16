from django.db import models
from apps.core.models import StatusModel


class Payment(StatusModel):
    """A payment received against an invoice."""
    METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("mobile", "Mobile Money"), ("cheque", "Cheque")]

    invoice = models.ForeignKey("finance.Invoice", on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    method = models.CharField(max_length=20, choices=METHOD, default="bank")
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.amount} on {self.payment_date}"
