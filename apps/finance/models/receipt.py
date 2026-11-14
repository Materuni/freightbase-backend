"""Client receipts: money received from a client once, split across that
client's invoices.

Each split is a Payment (with `receipt` set), so an invoice works out paid /
outstanding / status the way it always has. Whatever is not split is the
client's credit and can be applied to later invoices. Receipts are banked
client money: they do not touch branch cash balances.
"""
from decimal import Decimal

from django.db import models
from django.db.models import Sum

from apps.core.models import StatusModel
from apps.finance.models.payment import Payment
from apps.sequences.prefixed import register_prefixed, save_with_number


class ClientReceipt(StatusModel):
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    receipt_number = models.CharField(max_length=50, unique=True, editable=False)
    client = models.ForeignKey("directory.Client", on_delete=models.PROTECT, related_name="receipts")
    currency = models.CharField(max_length=3, choices=CURRENCY)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    receipt_date = models.DateField()
    payment_method = models.CharField(max_length=20, choices=Payment.METHOD, default="bank")
    reference = models.CharField(max_length=100, blank=True, help_text="Bank reference, cheque number, etc.")
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="client_receipts_recorded")
    #: The Save button's one-time key: the same attempt sent twice records once.
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="client_receipts_cancelled")
    cancel_reason = models.TextField(blank=True)

    class Meta(StatusModel.Meta):
        ordering = ["-receipt_date", "-created_at"]
        indexes = [models.Index(fields=["client", "currency"])]

    def __str__(self):
        return f"{self.receipt_number} — {self.currency} {self.amount}"

    @property
    def is_cancelled(self) -> bool:
        return self.cancelled_at is not None

    def allocated(self) -> Decimal:
        """Split onto invoices so far (cancelled splits are soft-deleted and
        drop out of `allocations`)."""
        return self.allocations.aggregate(t=Sum("amount"))["t"] or Decimal("0.00")

    def unallocated(self) -> Decimal:
        """The part still held as the client's credit."""
        if self.is_cancelled:
            return Decimal("0.00")
        return self.amount - self.allocated()

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            return save_with_number(
                self, "receipt_number", key="client_receipt", code="RCT",
                save=lambda: super(ClientReceipt, self).save(*args, **kwargs),
            )
        return super().save(*args, **kwargs)


register_prefixed(ClientReceipt, "receipt_number", key="client_receipt", code="RCT", label="Client receipts")
