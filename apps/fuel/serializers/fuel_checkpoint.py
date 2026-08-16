from rest_framework import serializers

from apps.fuel.models import FuelCheckpoint, FuelCheckpointCity, FuelConsumptionCheckpoint, TripFuelCheckpoint


class FuelCheckpointCitySerializer(serializers.ModelSerializer):
    class Meta:
        model = FuelCheckpointCity
        fields = ["id", "city_name", "country", "latitude", "longitude", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class FuelCheckpointSerializer(serializers.ModelSerializer):
    from_location_name = serializers.CharField(source="from_location.city_name", read_only=True)
    to_location_name = serializers.CharField(source="to_location.city_name", read_only=True)

    class Meta:
        model = FuelCheckpoint
        fields = [
            "id", "from_location", "to_location", "from_location_name", "to_location_name",
            "fuel_ratio", "truck_type", "distance_km", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class TripFuelCheckpointSerializer(serializers.ModelSerializer):
    from_location_name = serializers.CharField(source="fuel_checkpoint.from_location.city_name", read_only=True)
    to_location_name = serializers.CharField(source="fuel_checkpoint.to_location.city_name", read_only=True)

    class Meta:
        model = TripFuelCheckpoint
        fields = ["id", "trip", "fuel_checkpoint", "from_location_name", "to_location_name", "sequence", "notes", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class FuelConsumptionCheckpointSerializer(serializers.ModelSerializer):
    vehicle_plate = serializers.CharField(source="truck_assignment.vehicle.plate_number", read_only=True)
    from_location_name = serializers.CharField(source="fuel_checkpoint.from_location.city_name", read_only=True)
    to_location_name = serializers.CharField(source="fuel_checkpoint.to_location.city_name", read_only=True)
    effective_fuel_ratio = serializers.SerializerMethodField()

    class Meta:
        model = FuelConsumptionCheckpoint
        fields = [
            "id", "truck_assignment", "vehicle_plate", "fuel_checkpoint", "from_location_name", "to_location_name",
            "from_odometer_reading", "to_odometer_reading", "fuel_ratio_override", "effective_fuel_ratio",
            "total_distance", "fuel_consumed_liters", "before_fuel_liters", "after_fuel_liters",
            "checkpoint_date", "recorded_by", "notes", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "total_distance", "fuel_consumed_liters", "before_fuel_liters", "after_fuel_liters",
            "recorded_by", "created_at", "updated_at",
        ]

    def get_effective_fuel_ratio(self, obj):
        ratio = obj.effective_fuel_ratio
        return str(ratio) if ratio is not None else None


class FuelConsumptionCheckpointUpdateSerializer(serializers.ModelSerializer):
    """Odometer-only update -- matches Thosmamis's own update-serializer scope."""

    class Meta:
        model = FuelConsumptionCheckpoint
        fields = ["from_odometer_reading", "to_odometer_reading", "checkpoint_date", "fuel_ratio_override", "notes"]

    def validate(self, attrs):
        to_odo = attrs.get("to_odometer_reading", getattr(self.instance, "to_odometer_reading", None))
        from_odo = attrs.get("from_odometer_reading", getattr(self.instance, "from_odometer_reading", None))
        if to_odo is not None and from_odo is not None and to_odo < from_odo:
            raise serializers.ValidationError({"to_odometer_reading": "Must be greater than or equal to from_odometer_reading."})
        return attrs
