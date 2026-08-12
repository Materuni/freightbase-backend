from rest_framework import serializers
from apps.fuel.models import FuelOrder, FuelOrderApproval


class FuelOrderSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    provider_name = serializers.CharField(source="provider.name", read_only=True, default=None)
    station_name = serializers.CharField(source="station.name", read_only=True, default=None)
    office_asset_name = serializers.CharField(source="office_asset.name", read_only=True, default=None)
    requested_by_name = serializers.CharField(source="requested_by.get_full_name", read_only=True, default=None)

    class Meta:
        model = FuelOrder
        fields = [
            "id", "order_number", "order_source", "vehicle", "vehicle_name", "trip", "truck_assignment",
            "clearance_file", "office_asset", "office_asset_name", "provider", "provider_name", "station", "station_name",
            "liters_requested", "liters_approved", "liters_issued", "currency", "unit_price", "total_cost",
            "payment_type", "order_status", "requested_by", "requested_by_name", "approved_by", "approved_at",
            "issued_by", "issued_at", "notes", "reference_code",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "order_number", "liters_approved", "liters_issued", "total_cost", "order_status",
            "requested_by", "approved_by", "approved_at", "issued_by", "issued_at",
            "status", "created_at", "updated_at",
        ]

    def create(self, validated_data):
        validated_data["requested_by"] = self.context["request"].user
        return super().create(validated_data)


class FuelOrderApprovalSerializer(serializers.ModelSerializer):
    approver_name = serializers.CharField(source="approver.get_full_name", read_only=True, default=None)

    class Meta:
        model = FuelOrderApproval
        fields = ["id", "fuel_order", "level", "approver", "approver_name", "status", "approved_liters", "notes", "decided_at"]
        read_only_fields = fields
