from rest_framework import serializers
from apps.cash.models import CashSystemConfiguration


class CashSystemConfigurationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashSystemConfiguration
        fields = [
            "id", "approval_levels",
            "first_level_approver_role", "first_level_max_amount",
            "second_level_approver_role", "second_level_max_amount",
            "head_of_finance_can_pay",
            "default_currency",
        ]
        read_only_fields = ["id"]
