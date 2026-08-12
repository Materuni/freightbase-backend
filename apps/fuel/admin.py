from django.contrib import admin
from apps.fuel.models import FuelProvider, FuelStation, FuelOrder, FuelOrderApproval, SettlementLedgerEntry

@admin.register(FuelProvider)
class FuelProviderAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "allows_credit")


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(FuelOrder)
class FuelOrderAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "order_status")


@admin.register(FuelOrderApproval)
class FuelOrderApprovalAdmin(admin.ModelAdmin):
    list_display = ("fuel_order", "level", "approver", "status")
    list_filter = ("status", "level")


@admin.register(SettlementLedgerEntry)
class SettlementLedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("provider", "entry_type", "medium", "amount_currency", "currency")
    list_filter = ("entry_type", "medium")


