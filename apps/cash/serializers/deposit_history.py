from rest_framework import serializers
from apps.cash.models import ContainerDepositStatusHistory, DepositRollOver


class ContainerDepositStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_username = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = ContainerDepositStatusHistory
        fields = ["id", "from_status", "to_status", "changed_by", "changed_by_username", "notes", "created_at"]
        read_only_fields = fields


class DepositRollOverSerializer(serializers.ModelSerializer):
    class Meta:
        model = DepositRollOver
        fields = ["id", "container_deposit", "clearance_file", "reason", "created_by", "created_at"]
        read_only_fields = ["id", "container_deposit", "created_by", "created_at"]
