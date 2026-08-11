from rest_framework import serializers
from apps.finance.models import Fine


class FineSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.get_full_name", read_only=True, default=None)
    remaining_balance = serializers.SerializerMethodField()
    monthly_payment = serializers.SerializerMethodField()

    class Meta:
        model = Fine
        fields = [
            "id", "employee", "employee_name", "amount", "currency", "start_date", "fine_term_months",
            "end_date", "description", "payment_status", "deduction_status",
            "remaining_balance", "monthly_payment", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "end_date", "payment_status", "status", "created_at", "updated_at"]

    def get_remaining_balance(self, obj):
        return obj.get_remaining_balance()

    def get_monthly_payment(self, obj):
        return obj.calculate_monthly_payment()
