from django.contrib import admin
from apps.fleet.models import Vehicle, Driver, VehicleInsurance, VehicleFine, ServiceType, VehicleService, VehicleNote

@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(VehicleInsurance)
class VehicleInsuranceAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "insurance_type", "policy_number", "insurance_expiry_date", "is_paid")
    list_filter = ("insurance_type", "is_paid")


@admin.register(VehicleFine)
class VehicleFineAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "violation_type", "fine_number", "fine_status", "payment_status")
    list_filter = ("fine_status", "payment_status")


@admin.register(ServiceType)
class ServiceTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "status")


@admin.register(VehicleService)
class VehicleServiceAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "service_date", "approval_status", "payment_status", "is_verified")
    list_filter = ("service_category", "approval_status", "payment_status", "is_verified")


@admin.register(VehicleNote)
class VehicleNoteAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "category", "priority", "resolution_status", "created_at")
    list_filter = ("category", "priority", "resolution_status")
