from django.conf import settings
from django.db import models, transaction
from django.db.models import Max

from apps.core.models import AuditedModel, StatusModel
from apps.sequences import registry as sequence_registry
from apps.sequences.services import current_year, next_number

TRIP_SEQUENCE_KEY = "trip"


class Trip(AuditedModel, StatusModel):
    """A transportation trip for a client, assigned to a vehicle/driver."""
    TRIP_STATUS = [("planned", "Planned"), ("in_transit", "In Transit"), ("delivered", "Delivered"),
                   ("returning", "Returning"), ("completed", "Completed"), ("cancelled", "Cancelled")]
    DIRECTION = [("go", "Go"), ("return", "Return")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    QUOTATION_MODE = [("manual", "Manual"), ("auto", "Auto")]

    # Identity: number within the year, shown as "001/2026" (reference) —
    # the shape Thosmamis's trip names use, without the client name in it.
    # reference is stored (it never changes once given) so lists can search
    # it and other modules can show it.
    trip_number = models.PositiveIntegerField(editable=False)
    trip_year = models.PositiveSmallIntegerField(editable=False)
    reference = models.CharField(max_length=50, unique=True, editable=False)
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

    class Meta(StatusModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["trip_year", "trip_number"], name="trip_number_unique_per_year"),
        ]

    def __str__(self):
        return f"{self.reference} ({self.origin} → {self.destination})"

    @staticmethod
    def format_reference(number, year) -> str:
        return f"{number:03d}/{year}"

    @classmethod
    def highest_number_used(cls, year: int) -> int:
        """Highest trip number on any trip of that year — deleted trips
        included, since their numbers are never given again."""
        return cls.all_objects.filter(trip_year=year).aggregate(m=Max("trip_number"))["m"] or 0

    def save(self, *args, **kwargs):
        """A new trip takes the next number of its year (the departure year,
        or this year when no departure date is set) from the tenant's counter
        (apps.sequences), inside the same transaction as the insert. A number
        passed in explicitly (an import of existing trips) is kept."""
        if not self._state.adding:
            return super().save(*args, **kwargs)
        if not self.trip_year:
            self.trip_year = self.departure_date.year if self.departure_date else current_year()
        with transaction.atomic():
            if not self.trip_number:
                self.trip_number = next_number(TRIP_SEQUENCE_KEY, self.trip_year)
            self.reference = self.format_reference(self.trip_number, self.trip_year)
            return super().save(*args, **kwargs)


sequence_registry.register(
    TRIP_SEQUENCE_KEY, "Trips",
    highest_used=Trip.highest_number_used,
    format_number=Trip.format_reference,
)
