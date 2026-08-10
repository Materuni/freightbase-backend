from rest_framework import serializers
from apps.clearance.models import ClearanceFileCreationDocument


class ClearanceFileCreationDocumentSerializer(serializers.ModelSerializer):
    uploaded_by_username = serializers.CharField(source="uploaded_by.username", read_only=True, default=None)

    class Meta:
        model = ClearanceFileCreationDocument
        fields = ["id", "clearance_file", "file", "original_filename", "uploaded_by", "uploaded_by_username", "created_at"]
        read_only_fields = ["id", "uploaded_by", "created_at"]
