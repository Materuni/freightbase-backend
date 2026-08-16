from django.contrib import admin
from apps.fuel.models import (
    FuelProvider, FuelStation, FuelOrder, FuelOrderApproval, SettlementLedgerEntry,
    TruckFuelBalance, TruckFuelTransaction, TruckFuelResetLog, OfficeAsset, FuelPriceSnapshot,
    FuelCheckpointCity, FuelCheckpoint, TripFuelCheckpoint, FuelConsumptionCheckpoint,
)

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


@admin.register(TruckFuelBalance)
class TruckFuelBalanceAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "current_liters", "reset_at")
    search_fields = ()


@admin.register(TruckFuelTransaction)
class TruckFuelTransactionAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "transaction_type", "liters", "balance_after", "transaction_date")
    list_filter = ("transaction_type",)


@admin.register(TruckFuelResetLog)
class TruckFuelResetLogAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "opening_liters", "previous_balance", "reset_at")


@admin.register(OfficeAsset)
class OfficeAssetAdmin(admin.ModelAdmin):
    list_display = ("name", "asset_type", "plate_or_identifier", "status")
    list_filter = ("asset_type", "status")


@admin.register(FuelPriceSnapshot)
class FuelPriceSnapshotAdmin(admin.ModelAdmin):
    list_display = ("provider", "price_per_liter", "currency", "effective_from", "effective_to")
    list_filter = ("currency",)


@admin.register(FuelCheckpointCity)
class FuelCheckpointCityAdmin(admin.ModelAdmin):
    list_display = ("city_name", "country")
    list_filter = ("country",)


@admin.register(FuelCheckpoint)
class FuelCheckpointAdmin(admin.ModelAdmin):
    list_display = ("from_location", "to_location", "truck_type", "fuel_ratio", "distance_km")
    list_filter = ("truck_type", "fuel_ratio")


@admin.register(TripFuelCheckpoint)
class TripFuelCheckpointAdmin(admin.ModelAdmin):
    list_display = ("trip", "fuel_checkpoint", "sequence")


@admin.register(FuelConsumptionCheckpoint)
class FuelConsumptionCheckpointAdmin(admin.ModelAdmin):
    list_display = ("truck_assignment", "fuel_checkpoint", "total_distance", "fuel_consumed_liters", "checkpoint_date")
    list_filter = ("fuel_checkpoint__truck_type",)


