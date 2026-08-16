from datetime import date

from django.conf import settings
from django.db import models, transaction, IntegrityError

from apps.core.models import StatusModel


class Trip(StatusModel):
    """A transportation trip for a client, assigned to a vehicle/driver."""
    TRIP_STATUS = [("planned", "Planned"), ("in_transit", "In Transit"), ("delivered", "Delivered"),
                   ("returning", "Returning"), ("completed", "Completed"), ("cancelled", "Cancelled")]
    DIRECTION = [("go", "Go"), ("return", "Return")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    QUOTATION_MODE = [("manual", "Manual"), ("auto", "Auto")]

    reference = models.CharField(max_length=50, unique=True, blank=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="trips")
    vehicle = models.ForeignKey("fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    driver = models.ForeignKey("fleet.Driver", null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    origin = models.CharField(max_length=150, blank=True)
    destination = models.CharField(max_length=150)
    direction = models.CharField(max_length=20, choices=DIRECTION, default="go")
    departure_date = models.DateField(null=True, blank=True)
    expected_return_date = models.DateField(null=True, blank=True)
    actual_return_date = models.DateField(null=True, blank=True)
    trip_status = models.CharField(max_length=20, choices=TRIP_STATUS, default="planned")
    quotation_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    quotation_mode = models.CharField(max_length=10, choices=QUOTATION_MODE, default="manual")
    total_quotation = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Total trip quotation when quotation_mode is auto (split equally across trucks).",
    )
    advance_payment_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text="Optional advance payment percentage (0–100).",
    )
    fx_rates = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Multipliers to trip currency: amount_in_currency * rate = amount_in_trip_currency. "
            "Example for USD trips: {'USD': 1.0, 'TZS': 0.0004} (1 USD = 2500 TZS)."
        ),
    )
    fx_rates_updated_at = models.DateTimeField(null=True, blank=True)
    fx_rates_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trip_fx_rates_updated",
    )
    description = models.TextField(blank=True, help_text="General trip description.")
    cancellation_reason = models.TextField(blank=True)
    special_instructions = models.TextField(
        blank=True, help_text="Free-text notes, including fuel-completion-gate override reasons (see trip_lifecycle.py).",
    )

    def __str__(self):
        return f"{self.reference} ({self.origin} → {self.destination})"

    @classmethod
    def _next_reference(cls, year: int | None = None) -> str:
        year = year or date.today().year
        prefix = f"TR{year}"
        last = cls.objects.filter(reference__startswith=prefix).order_by("-reference").first()
        seq = int(last.reference[len(prefix):]) + 1 if last else 1
        return f"{prefix}{seq:03d}"

    def save(self, *args, **kwargs):
        if not self.reference:
            year = self.departure_date.year if self.departure_date else date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        type(self).objects.select_for_update().filter(
                            reference__startswith=f"TR{year}"
                        )[:1]
                        self.reference = self._next_reference(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.reference = ""
            raise IntegrityError("Could not allocate a unique trip reference after retries.")
        return super().save(*args, **kwargs)
