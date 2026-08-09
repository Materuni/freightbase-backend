from rest_framework import serializers
from apps.cash.models import RequestApproval


class RequestApprovalSerializer(serializers.ModelSerializer):
    approver_username = serializers.CharField(source="approver.username", read_only=True)

    class Meta:
        model = RequestApproval
        fields = ["id", "level", "approver", "approver_username", "status", "approved_amount", "notes", "decided_at"]
        read_only_fields = fields
