from rest_framework import serializers
from apps.finance.models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    receipt_number = serializers.CharField(source="receipt.receipt_number", read_only=True, default=None)
    # Who took the money in: the person who recorded the client receipt.
    recorded_by = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ["id", "invoice", "amount", "payment_date", "method", "reference", "notes",
                  "receipt", "receipt_number", "recorded_by", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "receipt", "receipt_number", "recorded_by", "status", "created_at", "updated_at"]

    def get_recorded_by(self, obj):
        user = obj.recorded_by or (obj.receipt.recorded_by if obj.receipt_id else None)
        return (user.get_full_name() or user.email) if user else None
