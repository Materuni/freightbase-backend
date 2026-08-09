from decimal import Decimal

from rest_framework import serializers

from apps.branches.currency import normalize_currency
from apps.branches.models import Branch, BranchTransaction


class _CurrencyAmountMixin:
    def validate_currency(self, value):
        canonical = normalize_currency(value)
        if not canonical:
            raise serializers.ValidationError(f"Unsupported currency: {value}")
        return canonical

    def validate_amount(self, value):
        if value <= Decimal("0"):
            raise serializers.ValidationError("amount must be greater than zero.")
        return value


class BranchDepositSerializer(_CurrencyAmountMixin, serializers.Serializer):
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)
    currency = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True, default="")


class BranchTransferSerializer(_CurrencyAmountMixin, serializers.Serializer):
    destination_branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all())
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)
    currency = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True, default="")


class BranchTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BranchTransaction
        fields = [
            "id", "branch", "destination_branch", "transaction_type", "currency", "amount",
            "status", "current_status", "previous_status",
            "balance_before", "balance_after", "description",
            "created_by", "decided_by", "created_at", "updated_at",
        ]
        read_only_fields = fields


class BranchTransactionApprovalSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
