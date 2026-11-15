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
    # Set when this payment is one split of a client receipt (money received
    # once and spread over several invoices). Empty for a payment recorded
    # straight on the invoice.
    receipt = models.ForeignKey("finance.ClientReceipt", null=True, blank=True,
                                on_delete=models.PROTECT, related_name="allocations")
    # The trip-side record of the same money, for a split onto a trip's
    # invoice: the trip's finance tab counts TripPayments, not invoice payments.
    trip_payment = models.OneToOneField("transportation.TripPayment", null=True, blank=True,
                                        on_delete=models.SET_NULL, related_name="invoice_payment")
    # Who took the money in (audit). For a receipt split it is the receipt's recorder.
    recorded_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="recorded_invoice_payments")
    # Set when the payment is cancelled (it is soft-deleted and stops counting).
    cancel_reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.amount} on {self.payment_date}"
