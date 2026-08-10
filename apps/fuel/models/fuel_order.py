from django.db import models
from apps.core.models import StatusModel


class FuelOrder(StatusModel):
    """A fuel order/issue for a vehicle. Tenant-scoped."""
    ORDER_STATUS = [("requested", "Requested"), ("approved", "Approved"),
                    ("issued", "Issued"), ("rejected", "Rejected")]

    order_number = models.CharField(max_length=50, unique=True)
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="fuel_orders")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")
    provider = models.ForeignKey("fuel.FuelProvider", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")
    station = models.ForeignKey("fuel.FuelStation", null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_orders")
    liters_requested = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    liters_issued = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    order_status = models.CharField(max_length=20, choices=ORDER_STATUS, default="requested")

    def __str__(self):
        return self.order_number
