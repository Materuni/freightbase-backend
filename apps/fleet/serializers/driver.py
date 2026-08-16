from rest_framework import serializers
from apps.fleet.models import Driver


class DriverSerializer(serializers.ModelSerializer):
    license_status = serializers.SerializerMethodField()

    def get_license_status(self, obj):
        return obj.get_driver_license_status()

    class Meta:
        model = Driver
        fields = ["id", "full_name", "license_number", "license_issued_date", "license_expiry_date",
                  "license_status", "phone", "assigned_vehicle", "driver_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "driver_status", "status", "created_at", "updated_at"]
