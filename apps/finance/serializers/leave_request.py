from rest_framework import serializers
from apps.finance.models import LeaveRequest


class LeaveRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.get_full_name", read_only=True, default=None)

    class Meta:
        model = LeaveRequest
        fields = [
            "id", "employee", "employee_name", "start_date", "end_date", "number_of_days", "reason",
            "amount", "currency", "payment_method",
            "approval_status", "approved_by", "approval_timestamp", "rejection_reason",
            "payment_status", "paid_by", "paid_at", "branch",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "number_of_days",
            "approval_status", "approved_by", "approval_timestamp", "rejection_reason",
            "payment_status", "paid_by", "paid_at", "branch",
            "status", "created_at", "updated_at",
        ]

    def validate(self, attrs):
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({"end_date": "End date must be on or after start date."})
        return attrs

    def create(self, validated_data):
        instance = LeaveRequest(**validated_data)
        try:
            instance.check_no_overlap()
        except ValueError as e:
            raise serializers.ValidationError({"start_date": str(e)})
        instance.save()
        return instance
