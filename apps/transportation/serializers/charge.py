from rest_framework import serializers
from apps.transportation.models import TripAdditionalCharge, TripAdditionalChargeVehicle


class TripAdditionalChargeCreateSerializer(serializers.Serializer):
    """Input shape for POST /trip-additional-charges/ -- creation goes
    through apps.transportation.services.trip_charge_service.create_trip_charge()
    (which also creates the mirrored InvoiceLineItem), not a plain
    ModelSerializer.create(). Matches Thosmamis's own separate
    TripAdditionalChargeCreateSerializer."""

    trip = serializers.UUIDField()
    charge_type = serializers.ChoiceField(choices=TripAdditionalCharge.CHARGE_TYPE)
    description = serializers.CharField(max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    period_start_date = serializers.DateField(required=False, allow_null=True)
    period_end_date = serializers.DateField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    currency = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    truck_assignment = serializers.UUIDField(required=False, allow_null=True)
    additional_truck_assignments = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    invoice = serializers.UUIDField(required=False, allow_null=True)


class TripAdditionalChargeSerializer(serializers.ModelSerializer):
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)
    additional_truck_assignment_ids = serializers.SerializerMethodField()

    class Meta:
        model = TripAdditionalCharge
        fields = [
            "id", "trip", "trip_reference", "truck_assignment", "charge_type", "description", "notes",
            "period_start_date", "period_end_date", "amount", "currency",
            "additional_truck_assignment_ids", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "currency", "status", "created_at", "updated_at"]

    def get_additional_truck_assignment_ids(self, obj):
        return list(obj.additional_trucks.values_list("truck_assignment_id", flat=True))


class TripAdditionalChargeVehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = TripAdditionalChargeVehicle
        fields = ["id", "charge", "truck_assignment", "created_at"]
        read_only_fields = ["id", "created_at"]
