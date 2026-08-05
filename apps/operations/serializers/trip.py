from rest_framework import serializers
from apps.operations.models import Trip


class TripSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    driver_name = serializers.CharField(source="driver.full_name", read_only=True, default=None)

    class Meta:
        model = Trip
        fields = ["id", "reference", "client", "client_name", "vehicle", "vehicle_name", "driver", "driver_name",
                  "origin", "destination", "direction", "departure_date", "expected_return_date",
                  "actual_return_date", "trip_status", "quotation_amount", "currency", "status",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
