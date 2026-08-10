from rest_framework import serializers
from apps.fleet.models import Driver


class DriverSerializer(serializers.ModelSerializer):
    class Meta:
        model = Driver
        fields = ["id", "full_name", "license_number", "phone", "assigned_vehicle", "driver_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "driver_status", "status", "created_at", "updated_at"]
