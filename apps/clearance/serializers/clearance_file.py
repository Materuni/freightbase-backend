from rest_framework import serializers
from apps.clearance.models import ClearanceFile


class ClearanceFileSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    file_type_name = serializers.CharField(source="file_type.name", read_only=True, default=None)
    clearance_sub_type_name = serializers.CharField(source="clearance_sub_type.name", read_only=True, default=None)
    workflow_type_name = serializers.CharField(source="workflow_type.name", read_only=True, default=None)
    current_stage_name = serializers.CharField(source="current_stage.name", read_only=True, default=None)
    assigned_to_email = serializers.CharField(source="assigned_to.email", read_only=True, default=None)

    class Meta:
        model = ClearanceFile
        fields = ["id", "file_number", "client", "client_name", "description", "file_type", "file_type_name",
                  "clearance_sub_type", "clearance_sub_type_name", "bl_number", "origin", "destination",
                  "currency", "priority", "file_status", "opened_date",
                  "file_reference_pad", "file_reference_tansad", "other_reference", "sub_client",
                  "client_invoice_number", "container_or_chasis",
                  "quotation_agreed", "agency_fee", "debt_note", "dollar_rate",
                  "workflow_type", "workflow_type_name",
                  "current_stage", "current_stage_name", "stage_due_at", "assigned_to", "assigned_to_email",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "file_number", "file_reference_pad", "file_reference_tansad",
                             "workflow_type", "current_stage", "stage_due_at", "assigned_to",
                             "status", "created_at", "updated_at"]
