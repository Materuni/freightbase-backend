from rest_framework import serializers
from apps.operations.models import ClearanceFile


class ClearanceFileSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    workflow_type_name = serializers.CharField(source="workflow_type.name", read_only=True, default=None)
    current_stage_name = serializers.CharField(source="current_stage.name", read_only=True, default=None)
    assigned_to_username = serializers.CharField(source="assigned_to.username", read_only=True, default=None)

    class Meta:
        model = ClearanceFile
        fields = ["id", "file_number", "client", "client_name", "file_type", "bl_number", "origin", "destination",
                  "currency", "priority", "file_status", "opened_date", "workflow_type", "workflow_type_name",
                  "current_stage", "current_stage_name", "stage_due_at", "assigned_to", "assigned_to_username",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "workflow_type", "current_stage", "stage_due_at", "assigned_to",
                             "status", "created_at", "updated_at"]
