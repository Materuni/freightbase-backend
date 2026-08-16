from rest_framework import serializers
from apps.cash.models import BulkPaymentBatch, CashRequest


class BulkPaymentBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = BulkPaymentBatch
        fields = [
            "id", "branch", "currency", "total_charges", "payment_method", "processed_by",
            "reference_number", "notes", "cancelled_at", "cancelled_by", "created_at",
        ]
        read_only_fields = fields


class BulkPaymentSerializer(serializers.Serializer):
    """Input for POST /cash-requests/bulk-pay/."""
    cash_requests = serializers.PrimaryKeyRelatedField(queryset=CashRequest.objects.all(), many=True)
    branch = serializers.UUIDField()
    payment_method = serializers.ChoiceField(choices=CashRequest.PAYMENT_METHOD, default="bank")
    total_charges = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    reference_number = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_cash_requests(self, value):
        if not value:
            raise serializers.ValidationError("At least one cash request is required.")
        return value
