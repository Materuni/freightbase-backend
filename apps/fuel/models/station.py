from django.db import models
from apps.core.models import StatusModel


class FuelStation(StatusModel):
    """A fuel station (belongs to a provider)."""
    name = models.CharField(max_length=150)
    provider = models.ForeignKey("fuel.FuelProvider", on_delete=models.CASCADE, related_name="stations")
    location = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.name
