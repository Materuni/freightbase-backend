from rest_framework import serializers
from apps.transportation.models import Trip, TruckAssignment


class TripSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    driver_name = serializers.CharField(source="driver.full_name", read_only=True, default=None)

    class Meta:
        model = Trip
        fields = ["id", "reference", "client", "client_name", "vehicle", "vehicle_name", "driver", "driver_name",
                  "origin", "destination", "direction", "departure_date", "expected_return_date",
                  "actual_return_date", "trip_status", "quotation_amount", "currency", "description",
                  "cancellation_reason", "special_instructions", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "reference", "trip_status", "cancellation_reason", "status", "created_at", "updated_at"]


class TruckAssignmentSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    driver_name = serializers.CharField(source="driver.full_name", read_only=True)

    class Meta:
        model = TruckAssignment
        fields = ["id", "trip", "vehicle", "vehicle_name", "driver", "driver_name", "assignment_status",
                  "quotation_amount", "departure_time", "arrival_time", "return_time",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "assignment_status", "departure_time", "arrival_time", "return_time",
                             "created_at", "updated_at"]
