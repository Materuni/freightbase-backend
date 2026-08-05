from rest_framework import serializers
from apps.fuel.models import FuelOrder


class FuelOrderSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    provider_name = serializers.CharField(source="provider.name", read_only=True, default=None)
    station_name = serializers.CharField(source="station.name", read_only=True, default=None)

    class Meta:
        model = FuelOrder
        fields = ["id", "order_number", "vehicle", "vehicle_name", "trip", "provider", "provider_name",
                  "station", "station_name", "liters_requested", "liters_issued", "unit_price", "total_cost",
                  "order_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
