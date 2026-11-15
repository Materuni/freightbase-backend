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
    payment_method = serializers.ChoiceField(choices=BranchTransaction.PAYMENT_METHODS, required=False, default="cash")
    description = serializers.CharField(required=False, allow_blank=True, default="")


class BranchTransferSerializer(_CurrencyAmountMixin, serializers.Serializer):
    destination_branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all())
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)
    currency = serializers.CharField()
    payment_method = serializers.ChoiceField(choices=BranchTransaction.PAYMENT_METHODS, required=False, default="cash")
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
    balance_effect = serializers.ChoiceField(
        choices=["in", "out", "none"], read_only=True,
        help_text="What this row did to the branch balance: in, out, or none (pending, rejected, "
                  "a bank/cheque payment, or the reversal of one).",
    )

    class Meta:
        model = BranchTransaction
        fields = [
            "id", "branch", "branch_name", "destination_branch", "destination_branch_name",
            "transaction_type", "currency", "amount", "payment_method",
            "status", "current_status", "previous_status",
            "balance_before", "balance_after", "balance_effect", "description",
            "created_by", "created_by_name", "decided_by", "decided_by_name", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_created_by_name(self, obj) -> str | None:
        return _person(obj.created_by)

    def get_decided_by_name(self, obj) -> str | None:
        return _person(obj.decided_by)


class BranchTransactionDetailSerializer(BranchTransactionSerializer):
    """One transaction with what it paid for, for the details window.

    The source is a generic link (a cash request, a salary, a fuel provider
    top-up, ...), read only here, never on the list, so a page of rows costs
    no extra query per row. A cash request comes with its own figures and
    people, as on Thosmamis's "Paid request" panel; any other source just
    says what it is."""

    principal_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    fee_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    source = serializers.SerializerMethodField()

    class Meta(BranchTransactionSerializer.Meta):
        fields = BranchTransactionSerializer.Meta.fields + ["principal_amount", "fee_amount", "source"]
        read_only_fields = fields

    def get_source(self, obj) -> dict | None:
        if not obj.source_content_type_id or not obj.source_object_id:
            return None
        model = obj.source_content_type.model_class()
        if model is None:
            return None
        try:
            item = model._base_manager.filter(pk=obj.source_object_id).first()
        except (ValueError, TypeError):
            item = None
        kind = obj.source_content_type.model
        label = str(model._meta.verbose_name).capitalize()
        if item is None:
            return {"kind": kind, "label": label, "id": obj.source_object_id, "title": "No longer available"}
        if kind == "cashrequest":
            return {
                "kind": kind,
                "label": "Cash request",
                "id": str(item.pk),
                "title": item.request_number,
                "description": item.description,
                "category": item.category.name if item.category_id else None,
                "currency": item.currency,
                "amount_requested": str(item.amount_requested),
                "amount_approved": str(item.amount_approved),
                "amount_paid": str(item.amount_paid),
                "payment_status": item.payment_status,
                "requested_by": _person(item.requested_by),
                "approved_by": _person(item.approved_by),
                "approved_at": item.approved_at.isoformat() if item.approved_at else None,
            }
        return {"kind": kind, "label": label, "id": str(item.pk), "title": str(item)}


class BranchTransactionApprovalSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
