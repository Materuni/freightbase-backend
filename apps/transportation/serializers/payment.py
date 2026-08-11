from rest_framework import serializers
from apps.transportation.models import TripPayment


class TripPaymentSerializer(serializers.ModelSerializer):
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)

    class Meta:
        model = TripPayment
        fields = [
            "id", "trip", "trip_reference", "payment_type", "amount", "currency", "payment_status",
            "payment_date", "received_date", "payment_method", "reference_number", "notes",
            "confirmed_by", "confirmed_at", "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "payment_status", "received_date", "confirmed_by", "confirmed_at",
            "status", "created_at", "updated_at",
        ]
