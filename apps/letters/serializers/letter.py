from rest_framework import serializers
from apps.letters.models import Letter


class LetterSerializer(serializers.ModelSerializer):
    sent_to_name = serializers.CharField(source="sent_to.name", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    signed_by_username = serializers.CharField(source="signed_by.username", read_only=True, default=None)

    class Meta:
        model = Letter
        fields = ["id", "reference_number", "subject", "content", "sent_to", "sent_to_name",
                  "department_address", "category", "category_name", "language", "approval_status",
                  "approved_by", "approved_by_username", "approved_at", "rejection_reason",
                  "signed_by", "signed_by_username", "signed_at", "letter_date", "sent_date",
                  "created_by", "created_by_username", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "reference_number", "approval_status", "approved_by", "approved_at",
                             "rejection_reason", "signed_by", "signed_at", "sent_date", "created_by",
                             "status", "created_at", "updated_at"]

    def create(self, validated_data):
        validated_data["created_by"] = self.context["request"].user
        return super().create(validated_data)
