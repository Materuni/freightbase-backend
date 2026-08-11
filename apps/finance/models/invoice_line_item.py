from decimal import Decimal

from django.db import models
from apps.core.models import StatusModel


class InvoiceLineItem(StatusModel):
    """A line item on an invoice. For trip invoices, links to
    TruckAssignment. StatusModel (not TimeStampedModel) so a voided line
    item (soft_delete()) drops out of the active-manager-backed
    invoice.line_items reverse relation used for the recompute below --
    same pattern Payment already relies on for invoice.payments."""

    invoice = models.ForeignKey("finance.Invoice", on_delete=models.CASCADE, related_name="line_items")
    truck_assignment = models.ForeignKey(
        "transportation.TruckAssignment", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="invoice_line_items",
    )
    additional_charge = models.OneToOneField(
        "transportation.TripAdditionalCharge", null=True, blank=True,
        on_delete=models.CASCADE, related_name="invoice_line_item",
        help_text="Set when this line item mirrors a TripAdditionalCharge (Detention, "
                   "Demurrage, etc). Left with truck_assignment=null on these rows -- "
                   "matches Thosmamis's own convention (transportation.services."
                   "trip_charge_service.create_trip_charge()), so any future "
                   "truck-assignment-driven quotation resync can key off this field "
                   "alone to skip charge-mirror rows.",
    )
    description = models.TextField()
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    line_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["line_order", "created_at"]
        indexes = [
            models.Index(fields=["invoice", "line_order"]),
        ]

    def __str__(self):
        return f"{self.invoice.invoice_number} - Line {self.line_order}: {self.description}"

    def save(self, *args, **kwargs):
        self.total_amount = (self.quantity or Decimal("0")) * (self.unit_price or Decimal("0"))
        super().save(*args, **kwargs)
        self._recompute_invoice_totals()

    def void(self, changed_by=None):
        """Soft-delete this line item and recompute the parent invoice's
        totals -- the viewset's perform_destroy uses this rather than a
        hard delete, matching StatusModel's soft-delete convention."""
        invoice = self.invoice
        self.soft_delete(changed_by=changed_by)
        self._recompute_invoice_totals()
        return invoice

    def _recompute_invoice_totals(self):
        from django.db.models import Sum

        invoice = self.invoice
        invoice.subtotal = invoice.line_items.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
        invoice.total_amount = invoice.subtotal + invoice.tax_amount
        invoice.save(update_fields=["subtotal", "total_amount", "updated_at"])
