from rest_framework import serializers
from apps.cash.models import CashRequest
from apps.cash.serializers.request_approval import RequestApprovalSerializer


class CashRequestSerializer(serializers.ModelSerializer):
    requested_by_email = serializers.CharField(source="requested_by.email", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.display_name", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    approvals = RequestApprovalSerializer(many=True, read_only=True)

    class Meta:
        model = CashRequest
        fields = ["id", "request_number", "description", "category", "category_name", "service_provider",
                  "trip", "clearance_file", "vehicle",
                  "is_office_request", "is_file_request", "is_transportation_request", "is_iou_request",
                  "currency", "amount_requested", "amount_approved", "amount_paid", "transaction_charges",
                  "urgency", "preferred_payment_method", "payment_status", "requested_by", "requested_by_email", "requested_by_name",
                  "approval_status", "approved_by", "approved_at", "approval_notes", "required_approval_levels",
                  "approvals", "status", "branch", "bulk_payment_batch", "created_at", "updated_at"]
        read_only_fields = ["id", "request_number", "amount_approved", "amount_paid", "payment_status",
                             "transaction_charges", "requested_by", "approval_status", "approved_by", "approved_at",
                             "approval_notes", "required_approval_levels", "status", "branch", "bulk_payment_batch",
                             "created_at", "updated_at"]

    def create(self, validated_data):
        validated_data["requested_by"] = self.context["request"].user
        return super().create(validated_data)
