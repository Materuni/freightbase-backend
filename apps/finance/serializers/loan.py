from rest_framework import serializers
from apps.finance.models import Loan


class LoanSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.get_full_name", read_only=True, default=None)
    guarantor_name = serializers.CharField(source="guarantor.get_full_name", read_only=True, default=None)
    remaining_balance = serializers.SerializerMethodField()
    monthly_payment = serializers.SerializerMethodField()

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
        ]

    def get_remaining_balance(self, obj):
        return obj.get_remaining_balance()

    def get_monthly_payment(self, obj):
        return obj.calculate_monthly_payment()
