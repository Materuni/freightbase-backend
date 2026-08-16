from rest_framework import serializers
from apps.fuel.models import FuelProvider


class FuelProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = FuelProvider
        fields = [
            "id", "name", "contact_phone", "account_reference", "default_currency",
            "cached_cash_balance", "cached_amount_owed", "credit_limit", "allows_credit",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "cached_cash_balance", "cached_amount_owed", "status", "created_at", "updated_at"]
