from rest_framework import serializers

from apps.fuel.models import OfficeAsset


class OfficeAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = OfficeAsset
        fields = ["id", "name", "plate_or_identifier", "asset_type", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
