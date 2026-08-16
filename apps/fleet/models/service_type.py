from django.db import models
from apps.core.models import StatusModel


class ServiceType(StatusModel):
    """Tenant-configurable vehicle service type catalog (e.g. Maintenance,
    Inspection, Repair). Matches Thosmamis's live `ServiceType`."""

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
