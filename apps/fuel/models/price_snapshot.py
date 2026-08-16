from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel


class FuelPriceSnapshot(StatusModel):
    """A provider's agreed price-per-liter at a point in time. FuelOrder
    already carries its own `unit_price` set manually at creation (Phase A);
    a snapshot exists so that price can be looked up/audited independently
    of any one order, matching Thosmamis's `FuelPriceSnapshot` -- reproducible
    conversions even if pump prices move later. Not yet wired into
    FuelOrder.save() as an automatic price source; that's a later
    refinement, not part of this phase's scope."""

    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    provider = models.ForeignKey("fuel.FuelProvider", on_delete=models.CASCADE, related_name="price_snapshots")
    station = models.ForeignKey("fuel.FuelStation", null=True, blank=True, on_delete=models.SET_NULL, related_name="price_snapshots")
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    price_per_liter = models.DecimalField(max_digits=12, decimal_places=4, validators=[MinValueValidator(Decimal("0.0001"))])
    effective_from = models.DateTimeField(default=timezone.now)
    effective_to = models.DateTimeField(null=True, blank=True)
    reference_document = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-effective_from"]

    def __str__(self):
        return f"{self.provider.name} @ {self.price_per_liter} {self.currency}/L"
