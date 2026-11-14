from rest_framework import serializers

from apps.clearance.models import ClearanceFile
from apps.clearance.serializers.clearance_file_document import ClearanceFileCreationDocumentSerializer
from apps.clearance.serializers.clearance_operational_status import ClearanceOperationalStatusEventSerializer
from apps.clearance.serializers.file_transfer import FileTransferSerializer
from apps.clearance.services.transfer_service import TransferService


class ClearanceFileSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    file_type_name = serializers.CharField(source="file_type.name", read_only=True, default=None)
    clearance_sub_type_name = serializers.CharField(source="clearance_sub_type.name", read_only=True, default=None)
    workflow_type_name = serializers.CharField(source="workflow_type.name", read_only=True, default=None)
    current_stage_name = serializers.CharField(source="current_stage.name", read_only=True, default=None)
    assigned_to_email = serializers.CharField(source="assigned_to.email", read_only=True, default=None)
    assigned_to_name = serializers.CharField(source="assigned_to.display_name", read_only=True, default=None)
    latest_clearance_status = serializers.SerializerMethodField()

    class Meta:
        model = ClearanceFile
        fields = ["id", "file_number", "file_year", "file_ref", "client", "client_name", "description", "file_type", "file_type_name",
                  "clearance_sub_type", "clearance_sub_type_name", "bl_number", "origin", "destination",
                  "currency", "priority", "file_status", "opened_date",
                  "file_reference_pad", "file_reference_tansad", "other_reference", "sub_client",
                  "client_invoice_number", "container_or_chasis",
                  "quotation_agreed", "agency_fee", "debt_note", "dollar_rate",
                  "workflow_type", "workflow_type_name",
                  "current_stage", "current_stage_name", "stage_due_at", "assigned_to", "assigned_to_email",
                  "assigned_to_name",
                  "latest_clearance_status",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "file_number", "file_year", "file_ref", "file_reference_pad", "file_reference_tansad",
                             "file_status", "workflow_type", "current_stage", "stage_due_at", "assigned_to",
                             "latest_clearance_status", "status", "created_at", "updated_at"]

    def get_latest_clearance_status(self, obj):
        annotated = getattr(obj, "latest_clearance_status", None)
        if annotated is not None:
            return annotated or None
        latest = obj.operational_status_events.select_related("status").first()
        return latest.status.name if latest else None


class ClearanceFileDetailSerializer(ClearanceFileSerializer):
    transfers = FileTransferSerializer(many=True, read_only=True)
    operational_status_events = ClearanceOperationalStatusEventSerializer(many=True, read_only=True)
    creation_documents = ClearanceFileCreationDocumentSerializer(many=True, read_only=True)
    action_permissions = serializers.SerializerMethodField()
    submit_hod_candidates = serializers.SerializerMethodField()
    transfer_candidates = serializers.SerializerMethodField()
    routing_policy = serializers.SerializerMethodField()
    status_department_type = serializers.SerializerMethodField()

    class Meta(ClearanceFileSerializer.Meta):
        fields = ClearanceFileSerializer.Meta.fields + [
            "transfers", "operational_status_events", "creation_documents", "action_permissions",
            "submit_hod_candidates", "transfer_candidates", "routing_policy", "status_department_type",
        ]

    def _tenant(self):
        request = self.context.get("request")
        return getattr(request, "tenant", None) if request else None

    def _user(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request else None

    def get_action_permissions(self, obj):
        return TransferService.get_action_permissions(obj, self._user(), self._tenant())

    def get_submit_hod_candidates(self, obj):
        return TransferService.get_submit_hod_candidates(obj, self._user(), self._tenant())

    def get_transfer_candidates(self, obj):
        perms = TransferService.get_action_permissions(obj, self._user(), self._tenant())
        if not perms.get("can_transfer"):
            return []
        return TransferService.get_transfer_candidates(obj, self._user(), self._tenant())

    def get_routing_policy(self, obj):
        return TransferService.get_workflow_policy(obj)

    def get_status_department_type(self, obj):
        return TransferService.infer_status_department_type(obj, self._user(), self._tenant())
