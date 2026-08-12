from rest_framework import serializers

from apps.fuel.models import TruckFuelBalance, TruckFuelTransaction


class TruckFuelBalanceSerializer(serializers.ModelSerializer):
    vehicle_plate = serializers.CharField(source="vehicle.plate_number", read_only=True)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)

    class Meta:
        model = TruckFuelBalance
        fields = [
            "id", "vehicle", "vehicle_plate", "vehicle_name", "current_liters",
            "reset_opening_liters", "reset_at", "reset_by", "reset_notes",
            "last_transaction_date", "notes", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "current_liters", "reset_opening_liters", "reset_at", "reset_by",
            "reset_notes", "last_transaction_date", "created_at", "updated_at",
        ]


class TruckFuelTransactionSerializer(serializers.ModelSerializer):
    vehicle_plate = serializers.CharField(source="vehicle.plate_number", read_only=True)
    fuel_order_number = serializers.CharField(source="fuel_order.order_number", read_only=True)

    class Meta:
        model = TruckFuelTransaction
        fields = [
            "id", "vehicle", "vehicle_plate", "transaction_type", "liters", "transaction_date",
            "fuel_order", "fuel_order_number", "truck_assignment", "odometer_reading",
            "consumption_location", "balance_before", "balance_after", "reference_code",
            "notes", "created_by", "created_at",
        ]
        read_only_fields = ["id", "balance_before", "balance_after", "created_by", "created_at"]
