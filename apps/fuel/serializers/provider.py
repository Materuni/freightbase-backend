from rest_framework import serializers
from apps.fuel.models import FuelProvider


class FuelProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = FuelProvider
        fields = ["id", "name", "contact_phone", "account_reference", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
