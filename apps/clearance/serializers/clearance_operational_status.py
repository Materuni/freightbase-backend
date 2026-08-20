from rest_framework import serializers

from apps.clearance.models import ClearanceStatusCatalog, ClearanceOperationalStatusEvent


class ClearanceStatusCatalogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClearanceStatusCatalog
        fields = ["id", "name", "department_type", "sort_order"]


class ClearanceOperationalStatusEventSerializer(serializers.ModelSerializer):
    status_name = serializers.CharField(source="status.name", read_only=True)
    changed_by_email = serializers.CharField(source="changed_by.email", read_only=True, default=None)
    changed_by_name = serializers.CharField(source="changed_by.display_name", read_only=True, default=None)

    class Meta:
        model = ClearanceOperationalStatusEvent
        fields = [
            "id", "status", "status_name", "changed_by", "changed_by_email", "changed_by_name",
            "rejection_notes", "created_at",
        ]
        read_only_fields = fields
