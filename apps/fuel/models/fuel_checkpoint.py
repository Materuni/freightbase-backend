from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import StatusModel


class FuelCheckpointCity(StatusModel):
    """A reusable location for route-segment fuel checkpoints. Matches
    Thosmamis's `FuelCheckpointCity` exactly."""

    city_name = models.CharField(max_length=200)
    country = models.CharField(max_length=100, default="Tanzania")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["country", "city_name"]
        constraints = [
            models.UniqueConstraint(fields=["city_name", "country"], name="unique_fuel_checkpoint_city"),
        ]

    def __str__(self):
        return f"{self.city_name}, {self.country}"


class FuelCheckpoint(StatusModel):
    """A reusable route segment (city to city) with a fuel-consumption ratio
    (liters per km) for a given truck type. Matches Thosmamis's
    `FuelCheckpoint` exactly, including its fixed ratio choice set."""

    FUEL_RATIO = [
        ("0.30", "0.30 L/km (30 L/100km)"), ("0.35", "0.35 L/km (35 L/100km)"),
        ("0.40", "0.40 L/km (40 L/100km)"), ("0.45", "0.45 L/km (45 L/100km)"),
        ("0.50", "0.50 L/km (50 L/100km)"), ("0.55", "0.55 L/km (55 L/100km)"),
    ]
    TRUCK_TYPE = [("empty", "Empty Truck"), ("loaded", "Loaded Truck")]

    from_location = models.ForeignKey("fuel.FuelCheckpointCity", on_delete=models.PROTECT, related_name="checkpoints_from")
    to_location = models.ForeignKey("fuel.FuelCheckpointCity", on_delete=models.PROTECT, related_name="checkpoints_to")
    fuel_ratio = models.CharField(max_length=5, choices=FUEL_RATIO)
    truck_type = models.CharField(max_length=10, choices=TRUCK_TYPE)
    distance_km = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        ordering = ["from_location", "to_location", "truck_type"]
        constraints = [
            models.UniqueConstraint(fields=["from_location", "to_location", "truck_type"], name="unique_fuel_checkpoint_segment"),
        ]

    def __str__(self):
        return f"{self.from_location} → {self.to_location} ({self.get_truck_type_display()}) {self.fuel_ratio} L/km"


class TripFuelCheckpoint(StatusModel):
    """A planned route segment for a trip -- lets a trip list its route in
    order before any consumption is recorded. Deleting a plan entry does
    not touch consumption rows already recorded for the segment. Matches
    Thosmamis's `TripFuelCheckpoint` exactly."""

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="planned_fuel_checkpoints")
    fuel_checkpoint = models.ForeignKey("fuel.FuelCheckpoint", on_delete=models.PROTECT, related_name="trip_plans")
    sequence = models.PositiveIntegerField(default=1)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["trip", "sequence", "id"]
        indexes = [
            models.Index(fields=["trip", "sequence"]),
        ]

    def __str__(self):
        return f"{self.trip_id} #{self.sequence}: {self.fuel_checkpoint}"
