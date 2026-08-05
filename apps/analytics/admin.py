from django.contrib import admin
from apps.analytics.models import ReportJob


@admin.register(ReportJob)
class ReportJobAdmin(admin.ModelAdmin):
    list_display = ("report_type", "tenant", "status", "row_count", "requested_by", "created_at")
    list_filter = ("status", "report_type")
