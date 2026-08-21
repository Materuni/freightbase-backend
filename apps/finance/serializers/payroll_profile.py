from rest_framework import serializers

from apps.finance.models import PayrollProfile


class PayrollProfileSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.display_name", read_only=True, default=None)
    employee_email = serializers.CharField(source="employee.email", read_only=True, default=None)

    class Meta:
        model = PayrollProfile
        fields = [
            "id", "employee", "employee_name", "employee_email",
            "base_salary", "currency", "payment_method", "account_number",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class PayrollProfileUpsertSerializer(serializers.ModelSerializer):
    """Bulk create-or-update: employee uniqueness is applied by update_or_create, not UniqueValidator."""

    class Meta:
        model = PayrollProfile
        fields = ["employee", "base_salary", "currency", "payment_method", "account_number"]
        extra_kwargs = {"employee": {"validators": []}}

