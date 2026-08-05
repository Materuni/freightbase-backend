from rest_framework import serializers
from apps.analytics.models import ReportJob
from apps.analytics.registry import REPORT_TYPES


class ReportJobSerializer(serializers.ModelSerializer):
    report_name = serializers.SerializerMethodField()
    requested_by_username = serializers.CharField(source="requested_by.username", read_only=True)
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = ReportJob
        fields = ["id", "report_type", "report_name", "filters_json", "status", "file_url", "row_count",
                  "requested_by", "requested_by_username", "error_message", "completed_at", "created_at"]
        read_only_fields = ["id", "status", "file_url", "row_count", "requested_by", "error_message",
                             "completed_at", "created_at"]

    def get_report_name(self, obj):
        entry = REPORT_TYPES.get(obj.report_type)
        return entry[0] if entry else obj.report_type

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url

    def validate_report_type(self, value):
        if value not in REPORT_TYPES:
            raise serializers.ValidationError("Unknown report type.")
        return value
