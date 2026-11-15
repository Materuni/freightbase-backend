from django.utils import timezone
from rest_framework import serializers

from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.services.fx_rates import normalize_fx_rates

HORSE_VEHICLE_TYPES = frozenset({"truck", "fuso"})


class TripSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True, default=None)
    driver_name = serializers.CharField(source="driver.full_name", read_only=True, default=None)
    truck_count = serializers.SerializerMethodField()
    truck_names = serializers.SerializerMethodField()
    fx_rates_updated_by_name = serializers.CharField(
        source="fx_rates_updated_by.get_full_name", read_only=True, allow_null=True,
    )
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True, default=None)
    updated_by_name = serializers.CharField(source="updated_by.display_name", read_only=True, default=None)

    class Meta:
        model = Trip
        fields = ["id", "reference", "trip_number", "trip_year", "client", "client_name", "vehicle", "vehicle_name", "driver", "driver_name",
                  "truck_count", "truck_names", "origin", "destination", "direction", "departure_date", "expected_return_date",
                  "actual_return_date", "trip_status", "quotation_amount", "currency", "quotation_mode",
                  "total_quotation", "advance_payment_percentage", "fx_rates", "fx_rates_updated_at",
                  "fx_rates_updated_by", "fx_rates_updated_by_name", "description",
                  "cancellation_reason", "special_instructions",
                  "created_by", "created_by_name", "updated_by", "updated_by_name",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "reference", "trip_number", "trip_year", "trip_status", "cancellation_reason", "status",
                            "fx_rates_updated_at", "fx_rates_updated_by", "created_by", "updated_by", "created_at", "updated_at"]

    @staticmethod
    def _live_assignments(obj):
        """The trip's trucks that count (not cancelled). The list view
        prefetches them as `live_assignments`, one query for the whole page;
        anywhere else they are read here."""
        live = getattr(obj, "live_assignments", None)
        if live is None:
            live = list(
                obj.truck_assignments.exclude(assignment_status="cancelled").select_related("vehicle", "trailer")
            )
            obj.live_assignments = live
        return live

    def get_truck_count(self, obj) -> int:
        return len(self._live_assignments(obj))

    def get_truck_names(self, obj) -> list[str]:
        """Plate of each truck (with its trailer), for the list's hover card."""
        return [assignment.get_truck_unit_display() for assignment in self._live_assignments(obj)]

    def validate(self, attrs):
        currency = attrs.get("currency") or getattr(self.instance, "currency", "TZS")
        fx_rates = attrs.get("fx_rates")

        if self.instance is None and not fx_rates:
            raise serializers.ValidationError({"fx_rates": "Exchange rates are required."})

        if fx_rates is not None:
            attrs["fx_rates"] = normalize_fx_rates(fx_rates, currency)
        elif "currency" in attrs and self.instance and attrs["currency"] != self.instance.currency:
            if self.instance.fx_rates:
                attrs["fx_rates"] = normalize_fx_rates(self.instance.fx_rates, attrs["currency"])

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if validated_data.get("fx_rates") and request and getattr(request, "user", None) and request.user.is_authenticated:
            validated_data["fx_rates_updated_at"] = timezone.now()
            validated_data["fx_rates_updated_by"] = request.user
        return super().create(validated_data)

    def update(self, instance, validated_data):
        request = self.context.get("request")
        if "fx_rates" in validated_data and validated_data["fx_rates"]:
            validated_data["fx_rates_updated_at"] = timezone.now()
            if request and getattr(request, "user", None) and request.user.is_authenticated:
                validated_data["fx_rates_updated_by"] = request.user
        return super().update(instance, validated_data)


class TruckAssignmentSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    vehicle_plate = serializers.CharField(source="vehicle.plate_number", read_only=True)
    trailer_name = serializers.CharField(source="trailer.name", read_only=True, allow_null=True)
    trailer_plate = serializers.CharField(source="trailer.plate_number", read_only=True, allow_null=True)
    truck_unit_display = serializers.SerializerMethodField()
    driver_name = serializers.CharField(source="driver.full_name", read_only=True)

    class Meta:
        model = TruckAssignment
        fields = ["id", "trip", "vehicle", "vehicle_name", "vehicle_plate", "trailer", "trailer_name",
                  "trailer_plate", "truck_unit_display", "driver", "driver_name", "assignment_status",
                  "quotation_amount", "cargo_type", "cargo_weight", "rate_per_tonne", "cargo_description",
                  "container_type", "container_number", "special_instructions",
                  "departure_time", "arrival_time", "return_time",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "assignment_status", "departure_time", "arrival_time", "return_time",
                             "created_at", "updated_at"]

    def get_truck_unit_display(self, obj):
        return obj.get_truck_unit_display()

    def validate(self, attrs):
        vehicle = attrs.get("vehicle") or getattr(self.instance, "vehicle", None)
        trailer = attrs.get("trailer") if "trailer" in attrs else getattr(self.instance, "trailer", None)

        if vehicle and vehicle.vehicle_type not in HORSE_VEHICLE_TYPES:
            raise serializers.ValidationError({"vehicle": "Horse must be a truck or fuso."})

        if trailer:
            if trailer.vehicle_type != "trailer":
                raise serializers.ValidationError({"trailer": "Selected vehicle is not a trailer."})
            if trailer.pk == getattr(vehicle, "pk", None):
                raise serializers.ValidationError({"trailer": "Trailer cannot be the same as the horse."})

        return attrs
