from django.contrib import admin
from apps.clearance.models import (
    ClearanceFile, ClearanceWorkflowType, ClearanceStage, ClearanceStatusEvent,
    ClearanceFileType, ClearanceSubFileType, ClearanceFileCreationDocument,
    ClearanceStatusCatalog, ClearanceOperationalStatusEvent, FileTransfer,
)

@admin.register(ClearanceFile)
class ClearanceFileAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "file_status", "file_type")


class ClearanceSubFileTypeInline(admin.TabularInline):
    model = ClearanceSubFileType
    extra = 1


@admin.register(ClearanceFileType)
class ClearanceFileTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "default_workflow_type", "status")
    inlines = [ClearanceSubFileTypeInline]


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


@admin.register(ClearanceStatusCatalog)
class ClearanceStatusCatalogAdmin(admin.ModelAdmin):
    list_display = ("name", "department_type", "status")


@admin.register(ClearanceOperationalStatusEvent)
class ClearanceOperationalStatusEventAdmin(admin.ModelAdmin):
    list_display = ("file", "status", "changed_by", "created_at")


@admin.register(FileTransfer)
class FileTransferAdmin(admin.ModelAdmin):
    list_display = ("file", "transfer_type", "from_user", "to_user", "created_at")


@admin.register(ClearanceFileCreationDocument)
class ClearanceFileCreationDocumentAdmin(admin.ModelAdmin):
    list_display = ("clearance_file", "original_filename", "uploaded_by", "created_at")
