from rest_framework import serializers
from apps.clearance.models import ClearanceFileType, ClearanceSubFileType


class ClearanceSubFileTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClearanceSubFileType
        fields = ["id", "clearance_file_type", "name", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class ClearanceFileTypeSerializer(serializers.ModelSerializer):
    sub_types = ClearanceSubFileTypeSerializer(many=True, read_only=True)
    default_workflow_type_name = serializers.CharField(source="default_workflow_type.name", read_only=True, default=None)

    class Meta:
        model = ClearanceFileType
        fields = ["id", "name", "default_workflow_type", "default_workflow_type_name", "sub_types",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "sub_types", "status", "created_at", "updated_at"]
