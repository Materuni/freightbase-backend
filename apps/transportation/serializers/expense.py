from rest_framework import serializers
from apps.transportation.models import TransportationExpense


class TransportationExpenseSerializer(serializers.ModelSerializer):
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)
    requested_by_name = serializers.SerializerMethodField()
    request_category = serializers.SerializerMethodField()
    payment_status = serializers.CharField(source="cash_request.payment_status", read_only=True, default=None)
    amount_paid = serializers.DecimalField(
        source="cash_request.amount_paid", max_digits=14, decimal_places=2, read_only=True, default=None,
    )
    cash_request_number = serializers.CharField(source="cash_request.request_number", read_only=True, default=None)
    truck_plate = serializers.SerializerMethodField()
    truck_unit_display = serializers.SerializerMethodField()

    class Meta:
        model = TransportationExpense
        fields = [
            "id", "trip", "trip_reference", "assignment", "cash_request", "cash_request_number",
            "category", "request_category", "operational_status", "payment_status",
            "amount_requested", "amount_approved", "amount_paid", "currency", "incurred_at", "description",
            "requested_by_name", "truck_plate", "truck_unit_display",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "operational_status", "amount_requested", "amount_approved", "amount_paid",
            "currency", "payment_status", "requested_by_name", "request_category",
            "cash_request_number", "truck_plate", "truck_unit_display",
            "status", "created_at", "updated_at",
        ]

    def get_requested_by_name(self, obj):
        user = getattr(obj.cash_request, "requested_by", None)
        return user.display_name if user else None

    def get_request_category(self, obj):
        category = getattr(obj.cash_request, "category", None)
        return category.name if category else None

    def get_truck_plate(self, obj):
        if obj.assignment_id and obj.assignment.vehicle_id:
            return obj.assignment.vehicle.plate_number
        return None

    def get_truck_unit_display(self, obj):
        if obj.assignment_id:
            return obj.assignment.get_truck_unit_display()
        return None
