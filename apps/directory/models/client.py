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

    name = models.CharField(max_length=200, db_index=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    tin_number = models.CharField(max_length=50, blank=True)
    company_registration_number = models.CharField(max_length=50, blank=True)
    service_type = models.CharField(max_length=20, choices=SERVICE_CHOICES, default="both", db_index=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True, default="Tanzania")
    physical_address = models.TextField(blank=True)
    postal_address = models.CharField(max_length=200, blank=True)

    # Transportation-specific (optional; relevant when service_type is transport/both)
    preferred_payment_terms = models.CharField(max_length=50, blank=True, help_text="e.g. '30 days', 'COD'")
    preferred_cargo_types = models.TextField(blank=True, help_text="e.g. 'Container, Loose, Transit'")
    logistics_contact_name = models.CharField(max_length=255, blank=True)
    logistics_contact_phone = models.CharField(max_length=20, blank=True)
    logistics_contact_email = models.EmailField(blank=True)

    # Clearance-specific (optional; relevant when service_type is clearance/both)
    import_license_number = models.CharField(max_length=100, blank=True)
    preferred_bonded_warehouse = models.CharField(max_length=100, blank=True)

    notes = models.TextField(blank=True)

    def __str__(self):
        return self.name
