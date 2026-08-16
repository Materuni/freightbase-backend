from django.db import models

from apps.core.models import StatusModel


class OfficeAsset(StatusModel):
    """An office vehicle or generator that consumes fuel outside of the
    trip/truck-assignment path -- matches Thosmamis's `OfficeAsset`
    (`FuelOrder.order_source='office'` already references this, see
    Phase A's `ORDER_SOURCE` choices)."""

    ASSET_TYPE = [("vehicle", "Vehicle"), ("generator", "Generator")]

    name = models.CharField(max_length=100)
    plate_or_identifier = models.CharField(max_length=100, blank=True)
    asset_type = models.CharField(max_length=20, choices=ASSET_TYPE, default="vehicle")

    class Meta:
        ordering = ["asset_type", "name"]
        indexes = [
            models.Index(fields=["asset_type"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.plate_or_identifier})" if self.plate_or_identifier else self.name
