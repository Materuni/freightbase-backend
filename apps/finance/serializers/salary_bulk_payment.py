from rest_framework import serializers
from apps.finance.models import SalaryBulkPaymentBatch


class SalaryBulkPaymentBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalaryBulkPaymentBatch
        fields = [
            "id", "branch", "currency", "total_charges", "payment_method", "processed_by",
            "reference_number", "notes", "cancelled_at", "cancelled_by", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "processed_by", "cancelled_at", "cancelled_by", "created_at", "updated_at"]
