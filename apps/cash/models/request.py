from datetime import date

from django.db import IntegrityError, models, transaction
from django.utils import timezone
from apps.core.models import StatusModel


class CashRequest(StatusModel):
    """A staff request for operating cash — fuel, tolls, repairs, office
    needs — distinct from client-facing Invoices in the Finance module.
    Single-level approve/reject; multi-step approval chains and bulk payment
    batching are a later-stage feature, not needed for a first working
    version of this workflow."""

    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    URGENCY = [("normal", "Normal"), ("urgent", "Urgent")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]
    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]

    request_number = models.CharField(max_length=50, unique=True, editable=False)
    description = models.TextField()
    category = models.ForeignKey("cash.RequestCategory", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    service_provider = models.ForeignKey("cash.ServiceProvider", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    trip = models.ForeignKey("operations.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    clearance_file = models.ForeignKey("operations.ClearanceFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")

    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    amount_requested = models.DecimalField(max_digits=14, decimal_places=2)
    amount_approved = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    urgency = models.CharField(max_length=10, choices=URGENCY, default="normal")
    preferred_payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD, default="cash")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")

    requested_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="cash_requests_made")
    approval_status = models.CharField(max_length=10, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.request_number

    def approve(self, user, *, amount=None, notes=""):
        self.approval_status = "approved"
        self.approved_by = user
        self.approved_at = timezone.now()
        self.amount_approved = amount if amount is not None else self.amount_requested
        self.approval_notes = notes
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "amount_approved", "approval_notes", "updated_at"])

    def reject(self, user, *, notes=""):
        self.approval_status = "rejected"
        self.approved_by = user
        self.approved_at = timezone.now()
        self.approval_notes = notes
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "approval_notes", "updated_at"])

    def record_payment(self, amount):
        self.amount_paid = self.amount_paid + amount
        self.payment_status = "paid" if self.amount_paid >= self.amount_approved else "partially_paid"
        self.save(update_fields=["amount_paid", "payment_status", "updated_at"])

    @classmethod
    def _next_request_number(cls, year: int) -> str:
        prefix = f"CR-{year}-"
        last = cls.objects.filter(request_number__startswith=prefix).order_by("-request_number").first()
        seq = int(last.request_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        if not self.request_number:
            year = date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        self.__class__.objects.select_for_update().filter(
                            request_number__startswith=f"CR-{year}-"
                        )[:1]
                        self.request_number = self._next_request_number(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.request_number = ""
            raise IntegrityError("Could not allocate a unique cash request number after retries.")
        return super().save(*args, **kwargs)
