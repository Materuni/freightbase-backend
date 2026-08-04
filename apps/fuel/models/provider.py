from django.db import models
from apps.core.models import StatusModel


class FuelProvider(StatusModel):
    """A fuel supplier the tenant buys from."""
    name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=20, blank=True)
    account_reference = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.name
