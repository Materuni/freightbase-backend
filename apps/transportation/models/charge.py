from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel, TimeStampedModel


class TripAdditionalCharge(StatusModel):
    """An ad-hoc billable charge on a trip (Detention, Demurrage, Border
    Delay, Storage, Other) -- owns exactly one mirrored `InvoiceLineItem`
    (via `InvoiceLineItem.additional_charge`), created through
    `apps.transportation.services.trip_charge_service.create_trip_charge()`,
    not directly. Matches Thosmamis's live `TripAdditionalCharge`
    (`apps/transportation/models/charge.py`)."""

    CHARGE_TYPE = [("detention", "Detention"), ("demurrage", "Demurrage"),
                   ("border_delay", "Border Delay"), ("storage", "Storage"), ("other", "Other")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="additional_charges")
    truck_assignment = models.ForeignKey(
        "transportation.TruckAssignment", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="additional_charges",
    )
    charge_type = models.CharField(max_length=20, choices=CHARGE_TYPE)
    description = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    period_start_date = models.DateField(null=True, blank=True)
    period_end_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["trip"]),
            models.Index(fields=["charge_type"]),
        ]

    def __str__(self):
        return f"{self.get_charge_type_display()} - {self.trip.reference} ({self.amount} {self.currency})"

    def get_all_truck_assignment_ids(self):
        ids = list(self.additional_trucks.values_list("truck_assignment_id", flat=True))
        if self.truck_assignment_id and self.truck_assignment_id not in ids:
            ids.insert(0, self.truck_assignment_id)
        return ids

    def cancel(self, user, reason):
        """Cancel this charge and its mirrored invoice line item;
        recompute the invoice. Matches Thosmamis's `cancel()` exactly."""
        from django.db import transaction

        if self.status == "deleted":
            raise ValueError("Charge is already cancelled.")

        with transaction.atomic():
            timestamp = timezone.now().strftime("%Y-%m-%d %H:%M")
            note = f"[{timestamp}] Cancelled: {reason}"
            self.notes = f"{self.notes}\n{note}" if self.notes else note
            self.soft_delete()
            self.save(update_fields=["notes", "updated_at"])

            line_item = getattr(self, "invoice_line_item", None)
            if line_item is not None and line_item.status != "deleted":
                invoice = line_item.void()
                invoice.mark_amended()
                invoice.update_status_from_payments()

        return self


class TripAdditionalChargeVehicle(TimeStampedModel):
    """Record-keeping link from a `TripAdditionalCharge` to an additional
    truck assignment beyond its primary one -- e.g. several trucks held
    together at one border stop. Never splits or multiplies the charge
    amount. Matches Thosmamis's `TripAdditionalChargeVehicle`."""

    charge = models.ForeignKey(TripAdditionalCharge, on_delete=models.CASCADE, related_name="additional_trucks")
    truck_assignment = models.ForeignKey(
        "transportation.TruckAssignment", on_delete=models.CASCADE, related_name="additional_charge_items",
    )

    class Meta:
        ordering = ["-created_at"]
        unique_together = [["charge", "truck_assignment"]]

    def __str__(self):
        return f"{self.truck_assignment_id} - charge #{self.charge_id}"
