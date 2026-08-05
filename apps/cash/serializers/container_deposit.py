from rest_framework import serializers
from apps.cash.models import ContainerDeposit


class ContainerDepositSerializer(serializers.ModelSerializer):
    shipping_line_name = serializers.CharField(source="shipping_line.name", read_only=True)

    class Meta:
        model = ContainerDeposit
        fields = ["id", "cash_request", "shipping_line", "shipping_line_name", "container_size",
                  "amount", "deposit_status", "refunded_at", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "refunded_at", "status", "created_at", "updated_at"]
