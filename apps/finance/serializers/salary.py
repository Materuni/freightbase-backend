from rest_framework import serializers

from apps.core.permissions import IsFinance, IsOwnerOrHOD
from apps.finance.models import Salary


class SalarySerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.display_name", read_only=True, default=None)
    month_display = serializers.CharField(source="get_month_display", read_only=True)
    can_approve = serializers.SerializerMethodField()
    can_reject = serializers.SerializerMethodField()
    can_pay = serializers.SerializerMethodField()
    can_cancel_payment = serializers.SerializerMethodField()

    class Meta:
        model = Salary
        fields = [
            "id", "employee", "employee_name", "month", "month_display", "year",
            "base_salary", "deductions", "bonuses", "total_amount", "currency",
            "approval_status", "approved_by", "approved_at", "approval_notes",
            "payment_status", "payment_method", "paid_by", "paid_at", "branch",
            "transaction_charges", "reference_number", "payment_notes", "bulk_payment_batch",
            "can_approve", "can_reject", "can_pay", "can_cancel_payment",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "total_amount", "approval_status", "approved_by", "approved_at", "approval_notes",
            "payment_status", "payment_method", "paid_by", "paid_at", "branch",
            "transaction_charges", "reference_number", "payment_notes", "bulk_payment_batch",
            "can_approve", "can_reject", "can_pay", "can_cancel_payment",
            "status", "created_at", "updated_at",
        ]

    def _request(self):
        return self.context.get("request")

    def _has(self, perm_cls):
        request = self._request()
        if not request:
            return False
        return perm_cls().has_permission(request, None)

    def get_can_approve(self, obj):
        return obj.approval_status == "pending" and self._has(IsOwnerOrHOD)

    def get_can_reject(self, obj):
        if obj.payment_status == "paid":
            return False
        return obj.approval_status != "rejected" and self._has(IsOwnerOrHOD)

    def get_can_pay(self, obj):
        return obj.approval_status == "approved" and obj.payment_status != "paid" and self._has(IsFinance)

    def get_can_cancel_payment(self, obj):
        return obj.payment_status == "paid" and self._has(IsFinance)
