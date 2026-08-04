from django.db import models
from apps.core.models import StatusModel


class Plan(StatusModel):
    """A subscription tier — fully dynamic and admin-editable (Plan
    Configuration Console), never hardcoded in application code. Changing
    price, seat limits or which plan is featured is a data change, not a
    deploy. A retired plan is archived, never deleted — existing subscribers
    must keep resolving to a real row."""

    code = models.SlugField(max_length=30, unique=True)  # e.g. "starter", "growth"
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    monthly_price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="TZS")
    user_cap = models.PositiveIntegerField(null=True, blank=True, help_text="Null = unlimited")
    is_featured = models.BooleanField(default=False, help_text="Highlighted as 'Most popular' on pricing pages")
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "monthly_price"]

    def __str__(self):
        return self.name
