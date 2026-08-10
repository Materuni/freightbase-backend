from django.contrib import admin
from apps.operations.models import (
    ClearanceFile, Trip, TruckAssignment, ClearanceWorkflowType, ClearanceStage, ClearanceStatusEvent,
)

@admin.register(ClearanceFile)
class ClearanceFileAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "file_status")


class ClearanceStageInline(admin.TabularInline):
    model = ClearanceStage
    extra = 1


@admin.register(ClearanceWorkflowType)
class ClearanceWorkflowTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "status")
    inlines = [ClearanceStageInline]


@admin.register(ClearanceStage)
class ClearanceStageAdmin(admin.ModelAdmin):
    list_display = ("name", "workflow_type", "order", "sla_hours")
    list_filter = ("workflow_type",)


@admin.register(ClearanceStatusEvent)
class ClearanceStatusEventAdmin(admin.ModelAdmin):
    list_display = ("file", "stage", "changed_by", "created_at")


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "trip_status")


@admin.register(TruckAssignment)
class TruckAssignmentAdmin(admin.ModelAdmin):
    list_display = ("trip", "vehicle", "driver", "assignment_status")
    list_filter = ("assignment_status",)


