from django.db import models
from apps.core.models import StatusModel


class ExBondFile(StatusModel):
    """A release record clearing some or all of an in-bond file's chassis out
    of the bond — the customs paperwork that ends the bonded-transit period."""

    inbond_file = models.ForeignKey("bond.InBondFile", on_delete=models.CASCADE, related_name="exbond_files")
    pad_number = models.CharField(max_length=100, blank=True)
    exbond_tansad_number = models.CharField(max_length=100, blank=True)
    exbond_tansad_date = models.DateField(null=True, blank=True)
    number_of_units = models.PositiveIntegerField(default=0)
    released_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Ex-bond for {self.inbond_file.reference_number}"
