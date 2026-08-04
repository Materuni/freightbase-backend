from django.contrib import admin
from apps.fuel.models import FuelProvider, FuelStation, FuelOrder

@admin.register(FuelProvider)
class FuelProviderAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(FuelOrder)
class FuelOrderAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


