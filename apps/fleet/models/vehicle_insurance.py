from datetime import date

from django.db import models
from apps.core.models import StatusModel


class VehicleInsurance(StatusModel):
    """Vehicle insurance tracking with expiry warnings. Matches Thosmamis's
    live `VehicleInsurance` (`apps/transportation/models/insurance.py`) --
    confirmed real, not simplified into a generic expense type the way an
    earlier, wrong-repo pass at this phase assumed. Multi-vehicle linking
    (Thosmamis's per-insurance-record additional-vehicle table) and the
    daily/weekly/monthly notification-cadence helpers are not ported --
    secondary conveniences beyond what this phase's compliance-visibility
    goal needs; the core expiry-tracking logic below is."""

    INSURANCE_TYPES = [("horse", "Horse (Truck)"), ("trailer", "Trailer")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="insurances")
    insurance_type = models.CharField(max_length=20, choices=INSURANCE_TYPES)
    insurance_provider = models.CharField(max_length=200)
    policy_number = models.CharField(max_length=100)
    insurance_start_date = models.DateField()
    insurance_expiry_date = models.DateField()
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    insurance_amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField(null=True, blank=True)
    is_paid = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-insurance_expiry_date"]
        indexes = [
            models.Index(fields=["vehicle", "insurance_type"]),
            models.Index(fields=["insurance_expiry_date"]),
        ]

    def __str__(self):
        return f"{self.vehicle.name} - {self.get_insurance_type_display()} ({self.policy_number})"

    def is_expired(self) -> bool:
        return date.today() > self.insurance_expiry_date

    def is_valid(self) -> bool:
        return not self.is_expired() and self.is_paid

    def days_until_expiry(self) -> int:
        return (self.insurance_expiry_date - date.today()).days

    def get_expiry_warning_level(self):
        days = self.days_until_expiry()
        if days < 0:
            return "expired"
        elif days <= 7:
            return "critical"
        elif days <= 30:
            return "warning"
        elif days <= 90:
            return "normal"
        return None

    def mark_paid(self, *, payment_date=None):
        self.is_paid = True
        self.payment_date = payment_date or date.today()
        self.save(update_fields=["is_paid", "payment_date", "updated_at"])
