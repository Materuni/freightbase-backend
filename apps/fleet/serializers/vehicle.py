from rest_framework import serializers
from apps.fleet.models import Vehicle


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = ["id", "name", "plate_number", "vehicle_type", "manufacturer", "model", "year", "capacity_tons", "operational_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
