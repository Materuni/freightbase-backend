from rest_framework import serializers
from apps.fleet.models import VehicleInsurance


class VehicleInsuranceSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    is_expired = serializers.SerializerMethodField()
    days_until_expiry = serializers.SerializerMethodField()
    expiry_warning_level = serializers.SerializerMethodField()

    def get_is_expired(self, obj):
        return obj.is_expired()

    def get_days_until_expiry(self, obj):
        return obj.days_until_expiry()

    def get_expiry_warning_level(self, obj):
        return obj.get_expiry_warning_level()

    class Meta:
        model = VehicleInsurance
        fields = ["id", "vehicle", "vehicle_name", "insurance_type", "insurance_provider", "policy_number",
                  "insurance_start_date", "insurance_expiry_date", "currency", "insurance_amount",
                  "payment_date", "is_paid", "notes", "is_expired", "days_until_expiry", "expiry_warning_level",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "payment_date", "is_paid", "status", "created_at", "updated_at"]
