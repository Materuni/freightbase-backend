from rest_framework import serializers
from apps.cash.models import RequestApproval


class RequestApprovalSerializer(serializers.ModelSerializer):
    approver_email = serializers.CharField(source="approver.email", read_only=True)
    approver_name = serializers.CharField(source="approver.display_name", read_only=True)

    class Meta:
        model = RequestApproval
        fields = ["id", "level", "approver", "approver_email", "approver_name", "status", "approved_amount", "notes", "decided_at"]
        read_only_fields = fields
