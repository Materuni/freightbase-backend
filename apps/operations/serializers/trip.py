from rest_framework import serializers
from apps.operations.models import Trip


class TripSerializer(serializers.ModelSerializer):
    class Meta:
        model = Trip
        fields = ["id", "reference", "client", "vehicle", "driver", "origin", "destination", "direction", "departure_date", "expected_return_date", "actual_return_date", "trip_status", "quotation_amount", "currency", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
