from rest_framework import serializers
from apps.clearance.models import ClearanceFileCreationDocument


class ClearanceFileCreationDocumentSerializer(serializers.ModelSerializer):
    uploaded_by_email = serializers.CharField(source="uploaded_by.email", read_only=True, default=None)
    file_url = serializers.SerializerMethodField()
    file_size_display = serializers.SerializerMethodField()

    class Meta:
        model = ClearanceFileCreationDocument
        fields = [
            "id", "clearance_file", "file", "file_url", "file_size_display",
            "original_filename", "uploaded_by", "uploaded_by_email", "created_at",
        ]
        read_only_fields = ["id", "uploaded_by", "created_at", "file_url", "file_size_display"]

    def get_file_url(self, obj):
        try:
            return obj.file.url if obj.file else None
        except Exception:
            return None

    def get_file_size_display(self, obj):
        try:
            size = obj.file.size
        except Exception:
            return ""
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"
