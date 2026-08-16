from rest_framework import serializers
from apps.cash.models import ContainerDeposit


class ContainerDepositSerializer(serializers.ModelSerializer):
    shipping_line_name = serializers.CharField(source="shipping_line.name", read_only=True)

    class Meta:
        model = ContainerDeposit
        fields = ["id", "cash_request", "shipping_line", "shipping_line_name", "container_size",
                  "amount", "deposit_status", "refunded_at", "status", "created_at", "updated_at"]
        # deposit_status is read-only here on purpose: the only legitimate way
        # to change it is through set_status()/mark_refunded()/roll_over(),
        # which log a ContainerDepositStatusHistory row — a direct PATCH would
        # be a second, silently-unaudited way to reach the same states.
        read_only_fields = ["id", "deposit_status", "refunded_at", "status", "created_at", "updated_at"]
