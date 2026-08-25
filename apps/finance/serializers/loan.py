from decimal import Decimal

from rest_framework import serializers
from apps.core.permissions import IsFinance
from apps.finance.models import Loan
from apps.finance.permissions import is_accountant, is_guarantor, is_hod, is_management


class LoanSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.display_name", read_only=True, default=None)
    guarantor_name = serializers.CharField(source="guarantor.display_name", read_only=True, default=None)
    remaining_balance = serializers.SerializerMethodField()
    monthly_payment = serializers.SerializerMethodField()
    can_approve_at = serializers.SerializerMethodField()
    can_pay = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = [
            "id", "employee", "employee_name", "amount", "currency", "start_date", "loan_term_months",
            "end_date", "description", "guarantor", "guarantor_name",
            "guarantor_approval_status", "guarantor_comment", "guarantor_approval_timestamp",
            "hod_approval_status", "hod_approved_by", "hod_comment", "hod_approval_timestamp",
            "accountant_approval_status", "accountant_approved_by", "accountant_comment", "accountant_approval_timestamp",
            "final_approval_status", "management_approved_by", "management_comment", "management_approval_timestamp",
            "payment_status", "payment_method", "repayment_status", "paid_by", "paid_at", "branch",
            "reference_number", "payment_notes", "remaining_balance", "monthly_payment",
            "can_approve_at", "can_pay",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "end_date",
            "guarantor_approval_status", "guarantor_comment", "guarantor_approval_timestamp",
            "hod_approval_status", "hod_approved_by", "hod_comment", "hod_approval_timestamp",
            "accountant_approval_status", "accountant_approved_by", "accountant_comment", "accountant_approval_timestamp",
            "final_approval_status", "management_approved_by", "management_comment", "management_approval_timestamp",
            "payment_status", "payment_method", "repayment_status", "paid_by", "paid_at", "branch",
            "reference_number", "payment_notes", "status", "created_at", "updated_at",
            "can_approve_at", "can_pay",
        ]

    def get_remaining_balance(self, obj):
        return obj.get_remaining_balance()

    def get_monthly_payment(self, obj):
        return obj.calculate_monthly_payment()

    def get_can_approve_at(self, obj):
        request = self.context.get("request")
        empty = {"guarantor": False, "hod": False, "accountant": False, "management": False}
        if not request:
            return empty
        return {
            "guarantor": obj.guarantor_approval_status == "pending" and is_guarantor(request, obj),
            "hod": obj.hod_approval_status == "pending" and is_hod(request),
            "accountant": obj.accountant_approval_status == "pending" and is_accountant(request),
            "management": obj.final_approval_status == "pending" and is_management(request),
        }

    def get_can_pay(self, obj):
        request = self.context.get("request")
        if not request:
            return False
        return obj.is_fully_approved() and obj.payment_status != "paid" and IsFinance().has_permission(request, None)

    def validate(self, attrs):
        amount = attrs.get("amount", getattr(self.instance, "amount", None))
        if amount is not None and Decimal(str(amount)) <= 0:
            raise serializers.ValidationError({"amount": "Amount must be greater than 0."})
        term = attrs.get("loan_term_months", getattr(self.instance, "loan_term_months", None))
        if term is not None and term < 1:
            raise serializers.ValidationError({"loan_term_months": "Loan term must be at least 1 month."})
        return attrs
