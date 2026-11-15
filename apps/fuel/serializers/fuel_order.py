from rest_framework import serializers
from apps.fuel.models import FuelOrder, FuelOrderApproval


class FuelOrderApprovalSerializer(serializers.ModelSerializer):
    approver_name = serializers.CharField(source="approver.get_full_name", read_only=True, default=None)

    class Meta:
        model = FuelOrderApproval
        fields = ["id", "fuel_order", "level", "approver", "approver_name", "status", "approved_liters", "notes", "decided_at"]
        read_only_fields = fields


class FuelOrderSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    provider_name = serializers.CharField(source="provider.name", read_only=True, default=None)
    station_name = serializers.CharField(source="station.name", read_only=True, default=None)
    office_asset_name = serializers.CharField(source="office_asset.name", read_only=True, default=None)
    office_asset_plate = serializers.CharField(source="office_asset.plate_or_identifier", read_only=True, default=None)
    requested_by_name = serializers.CharField(source="requested_by.get_full_name", read_only=True, default=None)
    approved_by_name = serializers.CharField(source="approved_by.get_full_name", read_only=True, default=None)
    issued_by_name = serializers.CharField(source="issued_by.get_full_name", read_only=True, default=None)
    # What the order is for, as the list and detail pages show it (Thosmamis'
    # "Fuel for" column): the trip or file number, its client, the truck.
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)
    clearance_file_ref = serializers.CharField(source="clearance_file.file_ref", read_only=True, default=None)
    client_name = serializers.SerializerMethodField()
    truck_unit = serializers.SerializerMethodField()
    truck_plates = serializers.SerializerMethodField()
    driver_name = serializers.CharField(source="truck_assignment.driver.full_name", read_only=True, default=None)
    provider_cash_balance = serializers.DecimalField(source="provider.cached_cash_balance", max_digits=14, decimal_places=2, read_only=True, default=None)
    provider_amount_owed = serializers.DecimalField(source="provider.cached_amount_owed", max_digits=14, decimal_places=2, read_only=True, default=None)
    approvals = FuelOrderApprovalSerializer(many=True, read_only=True)
    next_approval_level = serializers.SerializerMethodField()
    # What the signed-in user may do with this order, so the page shows only those buttons.
    can_approve = serializers.SerializerMethodField()
    can_manage = serializers.SerializerMethodField()

    class Meta:
        model = FuelOrder
        fields = [
            "id", "order_number", "order_source", "vehicle", "vehicle_name", "trip", "trip_reference", "truck_assignment",
            "truck_unit", "truck_plates", "driver_name", "clearance_file", "clearance_file_ref", "client_name",
            "office_asset", "office_asset_name", "office_asset_plate", "provider", "provider_name",
            "provider_cash_balance", "provider_amount_owed", "station", "station_name",
            "liters_requested", "liters_approved", "liters_issued", "currency", "unit_price", "total_cost",
            "payment_type", "order_status", "requested_by", "requested_by_name", "approved_by", "approved_by_name",
            "approved_at", "issued_by", "issued_by_name", "issued_at", "notes", "reference_code",
            "required_approval_levels", "next_approval_level", "approvals", "can_approve", "can_manage",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "order_number", "liters_approved", "liters_issued", "total_cost", "order_status",
            "requested_by", "approved_by", "approved_at", "issued_by", "issued_at",
            "required_approval_levels", "status", "created_at", "updated_at",
        ]

    def get_client_name(self, obj):
        source = obj.trip or obj.clearance_file
        client = getattr(source, "client", None)
        return getattr(client, "name", None)

    def get_truck_unit(self, obj):
        if obj.truck_assignment_id:
            return obj.truck_assignment.get_truck_unit_display()
        if obj.vehicle_id:
            return obj.vehicle.plate_number
        return None

    @staticmethod
    def _next_level(obj):
        """FuelOrder.next_required_level(), read from the prefetched approvals
        so a list page does not query once per row."""
        if obj.order_status != "pending":
            return None
        decided = {a.level for a in obj.approvals.all()}
        for level in range(1, obj.required_approval_levels + 1):
            if level not in decided:
                return level
        return None

    def get_truck_plates(self, obj):
        """Every truck the fuel is for, for the list's "plate +N" cell: the
        order's own truck, or -- a trip order with no single truck -- each
        truck still on the trip."""
        one = self.get_truck_unit(obj)
        if one:
            return [one]
        if obj.trip_id:
            return [
                a.get_truck_unit_display()
                for a in obj.trip.truck_assignments.all()
                if a.assignment_status != "cancelled"
            ]
        return []

    def get_next_approval_level(self, obj):
        return self._next_level(obj)

    def _request(self):
        return self.context.get("request")

    def _cached(self, key, compute):
        # Permission answers depend on the user, not the row: work each out once per response.
        cache = self.context.setdefault("_fuel_perm_cache", {})
        if key not in cache:
            cache[key] = compute()
        return cache[key]

    def get_can_approve(self, obj):
        request = self._request()
        level = self._next_level(obj)
        if request is None or level is None or not getattr(request, "tenant", None):
            return False
        from apps.cash.models import CashSystemConfiguration
        from apps.cash.permissions import can_approve_at_level
        config = self._cached("config", CashSystemConfiguration.get_or_create_default)
        return self._cached(("approve", level), lambda: can_approve_at_level(request, config, level))

    def get_can_manage(self, obj):
        request = self._request()
        if request is None or not getattr(request, "tenant", None):
            return False
        from apps.fuel.permissions import can_manage_fuel_orders
        return self._cached("manage", lambda: can_manage_fuel_orders(request))

    def create(self, validated_data):
        validated_data["requested_by"] = self.context["request"].user
        return super().create(validated_data)
