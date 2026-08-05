from rest_framework import serializers
from apps.bond.models import BondAccount


class BondAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = BondAccount
        fields = ["id", "account_number", "bond_type", "taxpayer_tin", "valid_from", "valid_to",
                  "unlimited_guarantee", "guarantee_amount", "current_balance", "status",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
