from rest_framework import serializers
from apps.finance.models import DeductionPayment


class DeductionPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeductionPayment
        fields = ["id", "fine", "employee", "salary", "amount", "payment_date", "description", "status", "created_at", "updated_at"]
        read_only_fields = fields
