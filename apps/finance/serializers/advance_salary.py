from rest_framework import serializers
from apps.finance.models import AdvanceSalaryRequest


class AdvanceSalaryRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.get_full_name", read_only=True, default=None)

    class Meta:
        model = AdvanceSalaryRequest
        fields = [
            "id", "employee", "employee_name", "amount", "currency", "request_date", "description",
            "approval_status", "approved_by", "approval_comment", "approval_timestamp",
            "payment_status", "payment_method", "is_deducted", "paid_by", "paid_at", "branch",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "approval_status", "approved_by", "approval_comment", "approval_timestamp",
            "payment_status", "is_deducted", "paid_by", "paid_at", "branch",
            "status", "created_at", "updated_at",
        ]
