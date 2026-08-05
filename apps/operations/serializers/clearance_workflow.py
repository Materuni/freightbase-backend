from rest_framework import serializers
from apps.operations.models import ClearanceWorkflowType, ClearanceStage, ClearanceStatusEvent


class ClearanceStageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClearanceStage
        fields = ["id", "workflow_type", "name", "order", "sla_hours", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class ClearanceWorkflowTypeSerializer(serializers.ModelSerializer):
    stages = ClearanceStageSerializer(many=True, read_only=True)

    class Meta:
        model = ClearanceWorkflowType
        fields = ["id", "name", "description", "stages", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "stages", "status", "created_at", "updated_at"]


class ClearanceStatusEventSerializer(serializers.ModelSerializer):
    stage_name = serializers.CharField(source="stage.name", read_only=True, default=None)
    changed_by_username = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = ClearanceStatusEvent
        fields = ["id", "file", "stage", "stage_name", "notes", "changed_by", "changed_by_username", "created_at"]
        read_only_fields = fields
