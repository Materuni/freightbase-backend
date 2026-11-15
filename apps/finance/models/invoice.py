from datetime import date

from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel
from apps.sequences.prefixed import register_prefixed, save_with_number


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

    def save(self, *args, **kwargs):
        """Per-tenant, per-year sequential numbering from the tenant's
        counter (apps.sequences), which is locked while a number is taken —
        Thosmamis's own generate_invoice_number() has no locking at all."""
        if not self.invoice_number:
            return save_with_number(
                self, "invoice_number", key="invoice", code="INV",
                save=lambda: super(Invoice, self).save(*args, **kwargs),
            )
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
        elif self.invoice_status in ("paid", "partially_paid"):
            # Nothing is paid any more (the payments were cancelled): back to
            # where it stood before any money came in.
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
        if self.invoice_status == "draft" and not self.sent_date:
            # Money came in on a draft: the client clearly has the invoice. Issue
            # it now so it is fixed (financial changes no longer rewrite it) and
            # nobody has to remember to mark it sent first.
            self.mark_as_sent(user=user)

        payment = Payment.objects.create(
            invoice=self, amount=amount, payment_date=payment_date or date.today(),
            method=method, reference=reference, notes=notes, recorded_by=user,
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
        # Today in the platform's time zone, as the Overdue tab and the
        # receivables totals count it — not UTC, which is still yesterday
        # until 03:00 in Dar es Salaam.
        return bool(self.due_date) and timezone.localdate() > self.due_date and self.invoice_status not in ("paid", "cancelled")

    def get_days_overdue(self):
        if self.is_overdue():
            return (timezone.localdate() - self.due_date).days
        return 0


register_prefixed(Invoice, "invoice_number", key="invoice", code="INV", label="Invoices")
