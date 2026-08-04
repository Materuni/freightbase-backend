from rest_framework import serializers
from apps.fuel.models import FuelOrder


class FuelOrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = FuelOrder
        fields = ["id", "order_number", "vehicle", "trip", "provider", "station", "liters_requested", "liters_issued", "unit_price", "total_cost", "order_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
