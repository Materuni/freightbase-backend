from rest_framework import serializers
from apps.letters.models import LetterCategory


class LetterCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = LetterCategory
        fields = ["id", "name", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
