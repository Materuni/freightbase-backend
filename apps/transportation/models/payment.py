from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel


class TripPayment(StatusModel):
    """A client payment against a trip -- advance/partial/final/
    adjustment. Matches Thosmamis's live `TripPayment`
    (`apps/transportation/models/payment.py`)."""

    PAYMENT_TYPE = [("advance", "Advance Payment"), ("partial", "Partial Payment"),
                     ("final", "Final Payment"), ("adjustment", "Adjustment")]
    PAYMENT_STATUS = [("pending", "Pending"), ("received", "Received"),
                       ("confirmed", "Confirmed"), ("cancelled", "Cancelled")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="payments")
    payment_type = models.CharField(max_length=20, choices=PAYMENT_TYPE)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="pending")
    payment_date = models.DateField()
    received_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(max_length=50, blank=True)
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    confirmed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="confirmed_trip_payments")
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        indexes = [
            models.Index(fields=["trip", "payment_type"]),
            models.Index(fields=["payment_status"]),
        ]

    def __str__(self):
        return f"{self.trip.reference} - {self.get_payment_type_display()} - {self.amount} {self.currency}"

    def save(self, *args, **kwargs):
        if self.payment_status in ("received", "confirmed") and not self.received_date:
            self.received_date = timezone.now().date()
        super().save(*args, **kwargs)

    def confirm(self, confirmed_by):
        if self.payment_status == "cancelled":
            raise ValueError("Cannot confirm a cancelled payment.")
        if self.payment_status == "confirmed":
            raise ValueError("Payment is already confirmed.")
        self.payment_status = "confirmed"
        self.confirmed_by = confirmed_by
        self.confirmed_at = timezone.now()
        self.save()
        return self
