
from django.db import models
from apps.core.models import StatusModel
from apps.sequences.prefixed import register_prefixed, save_with_number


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

    def save(self, *args, **kwargs):
        if not self.reference_number:
            return save_with_number(
                self, "reference_number", key="bond_file", code="BOND",
                save=lambda: super(InBondFile, self).save(*args, **kwargs),
            )
        return super().save(*args, **kwargs)


register_prefixed(InBondFile, "reference_number", key="bond_file", code="BOND", label="Bond files")
