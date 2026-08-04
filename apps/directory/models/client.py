from django.db import models
from apps.core.models import StatusModel


class Client(StatusModel):
    """A customer of the tenant company (a business that uses this tenant's
    clearing/forwarding/transport services). Lives in the tenant schema, so each
    tenant's client list is fully isolated."""

    SERVICE_CHOICES = [
        ("clearance", "Clearance"),
        ("transport", "Transport"),
        ("both", "Both"),
    ]

    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    tin_number = models.CharField(max_length=50, blank=True)
    service_type = models.CharField(max_length=20, choices=SERVICE_CHOICES, default="both")
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True, default="Tanzania")

    def __str__(self):
        return self.name
