from django.db import models
from apps.core.models import StatusModel


class RequestCategory(StatusModel):
    """Canonical category a cash request falls under (fuel, tolls, office
    supplies, etc.) — dynamic so it never needs a code change to add one."""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ServiceProvider(StatusModel):
    """Canonical workshop/vendor a cash request pays out to — avoids
    duplicate/typo'd names accumulating in free-text fields."""
    name = models.CharField(max_length=200, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ShippingLine(StatusModel):
    """Master list of shipping lines container deposits are paid to."""
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
