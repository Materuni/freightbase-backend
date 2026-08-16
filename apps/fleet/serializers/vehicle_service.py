from rest_framework import serializers
from apps.fleet.models import VehicleService


class VehicleServiceSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    service_type_names = serializers.SerializerMethodField()

    def get_service_type_names(self, obj):
        return [t.name for t in obj.service_types.all()]

    class Meta:
        model = VehicleService
        fields = ["id", "vehicle", "vehicle_name", "service_date", "service_category", "service_types",
                  "service_type_names", "service_description", "service_provider", "service_cost", "currency",
                  "approval_status", "feedback_description", "approved_by",
                  "payment_status", "amount_paid", "branch", "invoice_number", "linked_trip",
                  "is_verified", "verified_by", "verification_date", "verification_notes",
                  "next_service_due_date", "notes", "created_by",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "approval_status", "feedback_description", "approved_by",
                             "payment_status", "amount_paid", "branch",
                             "is_verified", "verified_by", "verification_date", "verification_notes",
                             "next_service_due_date", "created_by",
                             "status", "created_at", "updated_at"]
