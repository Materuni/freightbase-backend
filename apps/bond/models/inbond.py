from datetime import date

from django.db import IntegrityError, models, transaction
from apps.core.models import StatusModel


class InBondFile(StatusModel):
    """A bonded-cargo-in-transit record — cargo moving under customs bond
    before duty is settled. The main record the Bond module revolves around;
    chassis/units, ex-bond releases and extensions all hang off this."""

    CLOSE_STATUS = [("pending", "Pending"), ("closed", "Closed")]
    LOCATION_CHOICES = [("kurasini", "Kurasini"), ("mikwambe", "Mikwambe"), ("both", "Both")]

    reference_number = models.CharField(max_length=50, unique=True, editable=False)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="bond_files")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="bond_files")
    bond_account = models.ForeignKey("bond.BondAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="bond_files")

    bl_number = models.CharField(max_length=50, blank=True)
    tansad_number = models.CharField(max_length=100, blank=True)
    pad_number = models.CharField(max_length=100, blank=True)
    number_of_units = models.PositiveIntegerField(default=0)
    bond_transportation_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    bond_inforce_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    location = models.CharField(max_length=10, choices=LOCATION_CHOICES, default="mikwambe")
    close_status = models.CharField(max_length=10, choices=CLOSE_STATUS, default="pending")
    agency_fee = models.DecimalField(
        max_digits=16, decimal_places=2, default=0,
        help_text="Recurring per-unit fee charged each billing cycle a chassis remains uncleared.",
    )

    # Cached counts, recomputed whenever a chassis unit under this file changes
    # (see ChassisUnit.save) — avoids an aggregate query on every list view.
    chassis_count = models.PositiveIntegerField(default=0)
    released_count = models.PositiveIntegerField(default=0)
    exited_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.reference_number

    def refresh_chassis_counts(self):
        units = self.chassis_units.filter(status="active")
        self.chassis_count = units.count()
        self.released_count = units.filter(released=True).count()
        self.exited_count = units.filter(exited=True).count()
        self.save(update_fields=["chassis_count", "released_count", "exited_count", "updated_at"])

    @classmethod
    def _next_reference_number(cls, year: int) -> str:
        prefix = f"BOND-{year}-"
        last = (
            cls.objects.filter(reference_number__startswith=prefix)
            .order_by("-reference_number").first()
        )
        seq = int(last.reference_number.rsplit("-", 1)[-1]) + 1 if last else 1
        return f"{prefix}{seq:04d}"

    def save(self, *args, **kwargs):
        if not self.reference_number:
            year = date.today().year
            for _ in range(5):
                try:
                    with transaction.atomic():
                        self.__class__.objects.select_for_update().filter(
                            reference_number__startswith=f"BOND-{year}-"
                        )[:1]
                        self.reference_number = self._next_reference_number(year)
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    self.reference_number = ""
            raise IntegrityError("Could not allocate a unique bond reference number after retries.")
        return super().save(*args, **kwargs)
