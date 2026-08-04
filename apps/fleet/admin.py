from django.contrib import admin
from apps.fleet.models import Vehicle, Driver

@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


