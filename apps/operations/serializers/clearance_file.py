from rest_framework import serializers
from apps.operations.models import ClearanceFile


class ClearanceFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClearanceFile
        fields = ["id", "file_number", "client", "file_type", "bl_number", "origin", "destination", "currency", "priority", "file_status", "opened_date", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
