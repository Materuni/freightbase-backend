from rest_framework import serializers
from apps.fuel.models import SettlementLedgerEntry


class SettlementLedgerEntrySerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True, default=None)

    class Meta:
        model = SettlementLedgerEntry
        fields = [
            "id", "provider", "provider_name", "fuel_order", "entry_type", "medium",
            "amount_currency", "currency", "balance_before", "balance_after",
            "reference_code", "description", "created_by", "status", "created_at", "updated_at",
        ]
        read_only_fields = fields
