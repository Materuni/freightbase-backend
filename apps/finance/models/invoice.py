from datetime import date

from django.db import IntegrityError, models, transaction
from django.utils import timezone
from apps.core.models import StatusModel


class Invoice(StatusModel):
    """A client invoice (against a clearance file or trip). Tenant-scoped.

    Kept the explicit clearance_file/trip dual-FK design rather than
    switching to Thosmamis's GenericForeignKey-to-trip-only approach -- both
    FKs already exist and are already referenced elsewhere (apps.cash). See
    rules.md."""
    INVOICE_TYPE = [("clearance", "Clearance"), ("transport", "Transport"), ("other", "Other")]
    INVOICE_STATUS = [("draft", "Draft"), ("sent", "Sent"), ("partially_paid", "Partially Paid"),
                      ("paid", "Paid"), ("overdue", "Overdue"), ("cancelled", "Cancelled")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    invoice_number = models.CharField(max_length=50, unique=True, editable=False)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="invoices")
    invoice_type = models.CharField(max_length=20, choices=INVOICE_TYPE, default="clearance")
    clearance_file = models.ForeignKey("clearance.ClearanceFile", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="invoices")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="invoices")
    invoice_status = models.CharField(max_length=20, choices=INVOICE_STATUS, default="draft")
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    notes = models.TextField(blank=True)
    sent_date = models.DateField(null=True, blank=True)
    sent_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices_sent")
    cancelled_date = models.DateField(null=True, blank=True)
    cancelled_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices_cancelled")
    cancellation_reason = models.TextField(blank=True)
    is_amended = models.BooleanField(default=False)
    amended_at = models.DateTimeField(null=True, blank=True)

    @property
    def outstanding_amount(self):
        return max(self.total_amount - self.paid_amount, 0)

    def __str__(self):
        return self.invoice_number

    @classmethod
    def _next_invoice_number(cls, year: int) -> str:
        prefix = f"INV-{year}-"
        last = cls.objects.filter(invoice_number__startswith=prefix).order_by("-invoice_number").first()
        seq = int(last.invoice_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        """Concurrency-safe per-tenant, per-year sequential numbering --
        same select_for_update-then-allocate technique as
        ClearanceFile.save()/CashRequest.save(). Deliberately safer than
        Thosmamis's own generate_invoice_number(), which has no locking at
        all (see architecture.md)."""
        if not self.invoice_number:
            year = date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        self.__class__.objects.select_for_update().filter(
                            invoice_number__startswith=f"INV-{year}-"
                        )[:1]
                        self.invoice_number = self._next_invoice_number(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.invoice_number = ""
            raise IntegrityError("Could not allocate a unique invoice number after retries.")
        return super().save(*args, **kwargs)

    def update_status_from_payments(self):
        """Recompute paid_amount/outstanding_amount from active payments
        and derive invoice_status. No-op for a cancelled invoice -- matches
        Thosmamis's own guard exactly (see design.md §2).

        The middle branch deliberately has no "only if not already paid"
        guard -- Thosmamis's own version has one (`if self.invoice_status
        not in ['PARTIALLY_PAID', 'PAID']`), which is a real bug: it means
        a PAID invoice whose total_amount grows afterward (e.g. a
        TripAdditionalCharge added post-payment, Module 4 Phase D) never
        gets demoted back to PARTIALLY_PAID even though outstanding_amount
        is now positive. Thosmamis works around this with a special-case
        correction inside create_trip_charge() rather than fixing the root
        cause; fixed here instead so every caller of this method benefits,
        not just the trip-charge path. See rules.md."""
        from django.db.models import Sum

        if self.invoice_status == "cancelled":
            return

        self.paid_amount = self.payments.aggregate(total=Sum("amount"))["total"] or 0

        if self.paid_amount >= self.total_amount and self.total_amount > 0:
            self.invoice_status = "paid"
        elif self.paid_amount > 0:
            self.invoice_status = "partially_paid"
        elif self.invoice_status == "paid":
            self.invoice_status = "sent" if self.sent_date else "draft"

        self.save(update_fields=["paid_amount", "invoice_status", "updated_at"])

    def record_payment(self, *, amount, payment_date=None, method="bank", reference="", notes="", user=None):
        """Single choke point for recording a payment: creates the Payment
        row and recomputes status from it. Replaces the view's previous
        inline duplicate of these two steps."""
        from apps.finance.models import Payment

        if amount is None or amount <= 0:
            raise ValueError("Amount must be positive.")
        if self.invoice_status == "cancelled":
            raise ValueError("Cannot record a payment against a cancelled invoice.")

        payment = Payment.objects.create(
            invoice=self, amount=amount, payment_date=payment_date or date.today(),
            method=method, reference=reference, notes=notes,
        )
        self.update_status_from_payments()
        return payment

    def mark_as_sent(self, user=None):
        if self.invoice_status == "draft":
            self.invoice_status = "sent"
            self.sent_date = timezone.now().date()
            if user:
                self.sent_by = user
            self.save(update_fields=["invoice_status", "sent_date", "sent_by", "updated_at"])
        return self

    def cancel(self, user=None, reason=""):
        if self.invoice_status != "cancelled":
            self.invoice_status = "cancelled"
            self.cancelled_date = timezone.now().date()
            self.cancellation_reason = reason
            if user:
                self.cancelled_by = user
            self.save(update_fields=["invoice_status", "cancelled_date", "cancelled_by", "cancellation_reason", "updated_at"])
        return self

    def mark_amended(self):
        """Flag that totals changed after this invoice was already sent.
        No-op for a draft invoice -- matches Thosmamis exactly."""
        if self.sent_date and self.invoice_status != "cancelled":
            self.is_amended = True
            self.amended_at = timezone.now()
            self.save(update_fields=["is_amended", "amended_at", "updated_at"])
        return self

    def is_overdue(self):
        return bool(self.due_date) and timezone.now().date() > self.due_date and self.invoice_status not in ("paid", "cancelled")

    def get_days_overdue(self):
        if self.is_overdue():
            return (timezone.now().date() - self.due_date).days
        return 0
