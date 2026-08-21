from rest_framework import serializers

from apps.fleet.models import Driver, Vehicle


class VehicleSerializer(serializers.ModelSerializer):
    default_driver = serializers.SerializerMethodField()
    default_driver_name = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = [
            "id", "name", "plate_number", "vehicle_type", "manufacturer", "model", "year", "capacity_tons",
            "operational_status", "status", "default_driver", "default_driver_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "default_driver", "default_driver_name", "created_at", "updated_at"]

    def get_default_driver(self, obj):
        driver = self._default_driver(obj)
        return str(driver.id) if driver else None

    def get_default_driver_name(self, obj):
        driver = self._default_driver(obj)
        return driver.full_name if driver else None

    def _default_driver(self, obj):
        cached = getattr(obj, "_default_driver_cache", None)
        if cached is not None:
            return cached
        driver = Driver.objects.filter(assigned_vehicle=obj, status="active").first()
        obj._default_driver_cache = driver
        return driver
