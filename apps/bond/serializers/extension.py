from rest_framework import serializers
from apps.bond.models import BondExtension


class BondExtensionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BondExtension
        fields = ["id", "inbond_file", "extension_number", "period_start", "period_end",
                  "extension_status", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
