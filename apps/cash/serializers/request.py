from rest_framework import serializers
from apps.cash.models import CashRequest, CashSystemConfiguration
from apps.cash.permissions import (
    can_approve_at_level, can_process_payment, can_reject_after_approval,
)
from apps.cash.serializers.request_approval import RequestApprovalSerializer


class CashRequestSerializer(serializers.ModelSerializer):
    requested_by_email = serializers.CharField(source="requested_by.email", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.display_name", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    approvals = RequestApprovalSerializer(many=True, read_only=True)
    can_approve = serializers.SerializerMethodField()
    can_reject = serializers.SerializerMethodField()
    can_pay = serializers.SerializerMethodField()
    can_cancel_payment = serializers.SerializerMethodField()

    class Meta:
        model = CashRequest
        fields = ["id", "request_number", "description", "category", "category_name", "service_provider",
                  "trip", "clearance_file", "vehicle",
                  "is_office_request", "is_file_request", "is_transportation_request", "is_iou_request",
                  "currency", "amount_requested", "amount_approved", "amount_paid", "transaction_charges",
                  "urgency", "preferred_payment_method", "payment_status", "requested_by", "requested_by_email", "requested_by_name",
                  "approval_status", "approved_by", "approved_at", "approval_notes", "required_approval_levels",
                  "approvals", "status", "branch", "bulk_payment_batch", "created_at", "updated_at",
                  "can_approve", "can_reject", "can_pay", "can_cancel_payment"]
        read_only_fields = ["id", "request_number", "amount_approved", "amount_paid", "payment_status",
                             "transaction_charges", "requested_by", "approval_status", "approved_by", "approved_at",
                             "approval_notes", "required_approval_levels", "status", "branch", "bulk_payment_batch",
                             "created_at", "updated_at",
                             "can_approve", "can_reject", "can_pay", "can_cancel_payment"]

    def _config(self):
        cached = getattr(self, "_cash_config", None)
        if cached is None:
            self._cash_config = CashSystemConfiguration.get_or_create_default()
        return self._cash_config

    def _http_request(self):
        return self.context.get("request")

    def get_can_approve(self, obj):
        request = self._http_request()
        if not request:
            return False
        if obj.status == "suspended" or obj.approval_status != "pending":
            return False
        level = obj.next_required_level()
        if level is None:
            return False
        return can_approve_at_level(request, self._config(), level)

    def get_can_reject(self, obj):
        request = self._http_request()
        if not request or obj.status == "suspended":
            return False
        if obj.approval_status == "approved":
            return can_reject_after_approval(request, obj, self._config())
        if obj.approval_status != "pending":
            return False
        level = obj.next_required_level()
        if level is None:
            return False
        return can_approve_at_level(request, self._config(), level)

    def get_can_pay(self, obj):
        request = self._http_request()
        if not request or obj.status == "suspended":
            return False
        if obj.approval_status != "approved" or obj.payment_status == "paid":
            return False
        return can_process_payment(request, obj, self._config())

    def get_can_cancel_payment(self, obj):
        request = self._http_request()
        if not request or obj.status == "suspended":
            return False
        if obj.payment_status not in ("paid", "partially_paid"):
            return False
        return can_process_payment(request, obj, self._config())

    def create(self, validated_data):
        validated_data["requested_by"] = self.context["request"].user
        return super().create(validated_data)
