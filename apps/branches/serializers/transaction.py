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


def _person(user):
    return (user.get_full_name() or user.email) if user else None


class BranchTransactionSerializer(serializers.ModelSerializer):
    # Names beside the ids, so a list can say which branch and who without
    # a second request per row.
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    destination_branch_name = serializers.CharField(source="destination_branch.name", read_only=True, default=None)
    created_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()

    class Meta:
        model = BranchTransaction
        fields = [
            "id", "branch", "branch_name", "destination_branch", "destination_branch_name",
            "transaction_type", "currency", "amount",
            "status", "current_status", "previous_status",
            "balance_before", "balance_after", "description",
            "created_by", "created_by_name", "decided_by", "decided_by_name", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_created_by_name(self, obj) -> str | None:
        return _person(obj.created_by)

    def get_decided_by_name(self, obj) -> str | None:
        return _person(obj.decided_by)


class BranchTransactionApprovalSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
