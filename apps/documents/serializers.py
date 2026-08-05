from django.contrib.contenttypes.models import ContentType
from rest_framework import serializers
from apps.documents.models import Document


class DocumentSerializer(serializers.ModelSerializer):
    uploaded_by_username = serializers.CharField(source="uploaded_by.username", read_only=True)
    file_size_display = serializers.SerializerMethodField()
    file_url = serializers.SerializerMethodField()
    model_name = serializers.CharField(source="content_type.model", read_only=True)

    class Meta:
        model = Document
        fields = ["id", "file", "file_url", "original_filename", "file_size", "file_size_display",
                  "mime_type", "document_type", "description", "model_name", "object_id",
                  "uploaded_by", "uploaded_by_username", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "file_url", "original_filename", "file_size", "file_size_display",
                             "mime_type", "model_name", "uploaded_by", "status", "created_at", "updated_at"]

    def get_file_size_display(self, obj):
        return obj.file_size_display()

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url


class DocumentUploadSerializer(serializers.ModelSerializer):
    """Accepts a plain (app_label, model_name) pair instead of requiring the
    caller to know a numeric content_type id — the frontend already knows
    the resource type (e.g. 'operations', 'clearancefile') it's attaching to."""

    app_label = serializers.CharField(write_only=True)
    model_name = serializers.CharField(write_only=True)

    class Meta:
        model = Document
        fields = ["id", "app_label", "model_name", "object_id", "file", "document_type", "description"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        try:
            attrs["content_type"] = ContentType.objects.get(
                app_label=attrs.pop("app_label"), model=attrs.pop("model_name").lower(),
            )
        except ContentType.DoesNotExist:
            raise serializers.ValidationError("Unknown resource type.")
        return attrs

    def create(self, validated_data):
        f = validated_data["file"]
        validated_data["original_filename"] = f.name
        validated_data["file_size"] = f.size
        validated_data["mime_type"] = getattr(f, "content_type", "") or ""
        validated_data["uploaded_by"] = self.context["request"].user
        return super().create(validated_data)
