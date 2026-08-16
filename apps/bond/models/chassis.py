from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel


class ChassisUnit(StatusModel):
    """A single chassis/unit moving under an in-bond file. Tracks its own
    release (out of the bond yard) and exit (physically left) events, plus
    whether it's been assigned to an ex-bond (`cleared`) -- a distinct,
    earlier workflow step from release/exit, and the signal that stops it
    from accruing further billing cycles (see BondInvoiceService)."""

    inbond_file = models.ForeignKey("bond.InBondFile", on_delete=models.CASCADE, related_name="chassis_units")
    exbond = models.ForeignKey(
        "bond.ExBondFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="chassis_units",
        help_text="Set by create-exbond when this chassis is assigned to an ex-bond release.",
    )
    chassis_number = models.CharField(max_length=50)
    cleared = models.BooleanField(default=False, help_text="Assigned to an ex-bond -- set by the create-exbond action (Phase B).")
    released = models.BooleanField(default=False)
    released_at = models.DateTimeField(null=True, blank=True)
    exited = models.BooleanField(default=False)
    exited_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.chassis_number

    def mark_released(self):
        self.released = True
        self.released_at = timezone.now()
        self.save(update_fields=["released", "released_at", "updated_at"])

    def mark_exited(self):
        self.exited = True
        self.exited_at = timezone.now()
        self.save(update_fields=["exited", "exited_at", "updated_at"])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.inbond_file.refresh_chassis_counts()
