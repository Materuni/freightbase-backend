from rest_framework import serializers
from apps.transportation.models import TransportationExpense


class TransportationExpenseSerializer(serializers.ModelSerializer):
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)

    class Meta:
        model = TransportationExpense
        fields = [
            "id", "trip", "trip_reference", "assignment", "cash_request", "category", "operational_status",
            "amount_requested", "amount_approved", "currency", "incurred_at", "description",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "operational_status", "amount_requested", "amount_approved", "currency",
            "status", "created_at", "updated_at",
        ]
