from datetime import date
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.db.models import Sum

from apps.core.models import StatusModel, StatusChoices


class BondInvoice(StatusModel):
    """One billing-cycle invoice for a bond file's recurring agency fee.
    Matches Thosmamis's `BondInvoice` (`apps/bond/models/invoice.py`):
    cycle-based, one active invoice per `(inbond_file, cycle_start,
    cycle_end)`. `amount` is a snapshot taken at generation time (see
    BondInvoiceService), never recomputed if `agency_fee` changes later."""

    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]

    inbond_file = models.ForeignKey("bond.InBondFile", on_delete=models.CASCADE, related_name="invoices")
    invoice_number = models.CharField(max_length=50, unique=True, editable=False)
    invoice_date = models.DateField()
    cycle_start = models.DateField()
    cycle_end = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    number_of_units = models.PositiveIntegerField(default=0)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-cycle_start"]
        indexes = [
            models.Index(fields=["inbond_file", "cycle_start", "cycle_end"]),
            models.Index(fields=["status", "payment_status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["inbond_file", "cycle_start", "cycle_end"],
                condition=models.Q(status=StatusChoices.ACTIVE),
                name="uniq_active_bond_invoice_cycle",
            ),
        ]

    def __str__(self):
        return f"{self.invoice_number} ({self.cycle_start}–{self.cycle_end})"

    @classmethod
    def _next_invoice_number(cls, year: int) -> str:
        prefix = f"BINV-{year}-"
        last = cls.objects.filter(invoice_number__startswith=prefix).order_by("-invoice_number").first()
        seq = int(last.invoice_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            year = date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        self.__class__.objects.select_for_update().filter(
                            invoice_number__startswith=f"BINV-{year}-"
                        )[:1]
                        self.invoice_number = self._next_invoice_number(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.invoice_number = ""
            raise IntegrityError("Could not allocate a unique bond invoice number after retries.")
        return super().save(*args, **kwargs)

    def record_payment(self, *, amount_paid, processed_by, payment_date=None, payment_method="", chassis_units=None, notes=""):
        """Record a payment and recompute payment_status from cumulative
        payments vs. amount. A real, working payment path -- Thosmamis's
        own `BondPaymentHistory` has no API create path to port (see
        rules.md's 2026-08-12 decision); this closes that gap rather than
        reproducing it."""
        from .invoice import BondPaymentHistory

        if amount_paid is None or amount_paid <= 0:
            raise ValueError("A positive amount_paid is required.")

        with transaction.atomic():
            invoice = BondInvoice.objects.select_for_update().get(pk=self.pk)
            already_paid = invoice.payments.aggregate(s=Sum("amount_paid"))["s"] or Decimal("0.00")
            if already_paid + amount_paid > invoice.amount:
                raise ValueError(
                    f"Payment would exceed the invoice's outstanding balance. "
                    f"Amount: {invoice.amount}, already paid: {already_paid}, attempted: {amount_paid}."
                )

            payment = BondPaymentHistory.objects.create(
                invoice=invoice, amount_paid=amount_paid, payment_date=payment_date,
                payment_method=payment_method, notes=notes, created_by=processed_by,
            )
            if chassis_units:
                payment.chassis_units.set(chassis_units)

            total_paid = already_paid + amount_paid
            if total_paid >= invoice.amount:
                invoice.payment_status = "paid"
            else:
                invoice.payment_status = "partially_paid"
            invoice.save(update_fields=["payment_status", "updated_at"])
            self.payment_status = invoice.payment_status

        return payment


class BondPaymentHistory(StatusModel):
    """A payment against a BondInvoice, optionally linked to the specific
    chassis it covers (audit/record-keeping, matches Thosmamis's
    `included_chassis_numbers` M2M). Never created directly -- always via
    `BondInvoice.record_payment()`."""

    PAYMENT_METHOD = [("cash", "Cash"), ("bank_transfer", "Bank Transfer"), ("cheque", "Cheque"), ("other", "Other")]

    invoice = models.ForeignKey("bond.BondInvoice", on_delete=models.CASCADE, related_name="payments")
    payment_date = models.DateField(null=True, blank=True)
    amount_paid = models.DecimalField(max_digits=16, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, blank=True)
    chassis_units = models.ManyToManyField("bond.ChassisUnit", related_name="bond_payments", blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="bond_payments_recorded")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Payment for {self.invoice.invoice_number}: {self.amount_paid}"
