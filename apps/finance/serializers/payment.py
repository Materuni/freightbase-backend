from rest_framework import serializers
from apps.finance.models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    receipt_number = serializers.CharField(source="receipt.receipt_number", read_only=True, default=None)

    class Meta:
        model = Payment
        fields = ["id", "invoice", "amount", "payment_date", "method", "reference", "notes",
                  "receipt", "receipt_number", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "receipt", "receipt_number", "status", "created_at", "updated_at"]
