from rest_framework import serializers
from apps.fleet.models import VehicleFine


class VehicleFineSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)

    class Meta:
        model = VehicleFine
        fields = ["id", "vehicle", "vehicle_name", "fine_date", "violation_type", "violation_location",
                  "fine_number", "issuing_authority", "fine_amount", "currency", "payment_date",
                  "fine_status", "payment_status", "driver_at_time", "trip", "notes", "branch",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "payment_date", "payment_status", "branch",
                             "status", "created_at", "updated_at"]
