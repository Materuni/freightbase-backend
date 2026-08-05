from django.db import models
from apps.core.models import StatusModel


class Organization(StatusModel):
    """An external organization official letters get sent to — a revenue
    authority, a port authority, a government agency."""

    COUNTRY_CHOICES = [("TZ", "Tanzania"), ("ZM", "Zambia")]

    name = models.CharField(max_length=200, unique=True)
    prefix = models.CharField(max_length=10, blank=True, help_text="Short code, e.g. 'TRA'")
    country = models.CharField(max_length=2, choices=COUNTRY_CHOICES, default="TZ")
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["country", "name"]

    def __str__(self):
        return self.name


class Address(StatusModel):
    """One of an organization's addresses — head office, a regional branch,
    a specific department. A letter can target a specific one."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="addresses")
    department = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100)
    street_address = models.TextField(blank=True)
    contact_person = models.CharField(max_length=100, blank=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["organization", "-is_default", "city"]

    def __str__(self):
        label = f"{self.department} — " if self.department else ""
        return f"{self.organization.name} ({label}{self.city})"

    def save(self, *args, **kwargs):
        if self.is_default:
            Address.objects.filter(organization=self.organization, is_default=True).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)
