from rest_framework import serializers
from apps.fleet.models import VehicleNote


class VehicleNoteSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name", read_only=True)
    resolved_by_username = serializers.CharField(source="resolved_by.username", read_only=True, default=None)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True, default=None)

    class Meta:
        model = VehicleNote
        fields = ["id", "vehicle", "vehicle_name", "linked_trip", "category", "priority", "title", "description",
                  "resolution_status", "resolved_by", "resolved_by_username", "resolved_at", "resolution_notes",
                  "created_by", "created_by_username", "created_at", "updated_at"]
        read_only_fields = ["id", "resolution_status", "resolved_by", "resolved_at", "resolution_notes",
                             "created_by", "created_at", "updated_at"]
