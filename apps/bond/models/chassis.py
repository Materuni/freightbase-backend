from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel


class ChassisUnit(StatusModel):
    """A single chassis/unit moving under an in-bond file. Tracks its own
    release (cleared from the bond yard) and exit (physically left) events."""

    inbond_file = models.ForeignKey("bond.InBondFile", on_delete=models.CASCADE, related_name="chassis_units")
    chassis_number = models.CharField(max_length=50)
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
