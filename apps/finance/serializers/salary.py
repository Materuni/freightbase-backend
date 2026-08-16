from rest_framework import serializers
from apps.finance.models import Salary


class SalarySerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.get_full_name", read_only=True, default=None)
    month_display = serializers.CharField(source="get_month_display", read_only=True)

    class Meta:
        model = Salary
        fields = [
            "id", "employee", "employee_name", "month", "month_display", "year",
            "base_salary", "deductions", "bonuses", "total_amount", "currency",
            "approval_status", "approved_by", "approved_at", "approval_notes",
            "payment_status", "payment_method", "paid_by", "paid_at", "branch",
            "transaction_charges", "reference_number", "payment_notes", "bulk_payment_batch",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "total_amount", "approval_status", "approved_by", "approved_at", "approval_notes",
            "payment_status", "payment_method", "paid_by", "paid_at", "branch",
            "transaction_charges", "reference_number", "payment_notes", "bulk_payment_batch",
            "status", "created_at", "updated_at",
        ]
