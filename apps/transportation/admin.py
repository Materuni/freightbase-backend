from django.contrib import admin
from apps.transportation.models import (
    ContractTermTemplate, Destination, TransportationExpense, Trip,
    TripAdditionalCharge, TripAdditionalChargeVehicle, TripContractTerm, TripPayment, TruckAssignment,
)


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "trip_status")


@admin.register(TruckAssignment)
class TruckAssignmentAdmin(admin.ModelAdmin):
    list_display = ("trip", "vehicle", "driver", "assignment_status")
    list_filter = ("assignment_status",)


@admin.register(TripPayment)
class TripPaymentAdmin(admin.ModelAdmin):
    list_display = ("trip", "payment_type", "amount", "currency", "payment_status")
    list_filter = ("payment_type", "payment_status")


@admin.register(TripAdditionalCharge)
class TripAdditionalChargeAdmin(admin.ModelAdmin):
    list_display = ("trip", "charge_type", "amount", "currency", "status")
    list_filter = ("charge_type", "status")


@admin.register(TripAdditionalChargeVehicle)
class TripAdditionalChargeVehicleAdmin(admin.ModelAdmin):
    list_display = ("charge", "truck_assignment")


@admin.register(ContractTermTemplate)
class ContractTermTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "is_default", "display_order")
    list_filter = ("is_default",)


@admin.register(TripContractTerm)
class TripContractTermAdmin(admin.ModelAdmin):
    list_display = ("trip", "template", "is_custom", "display_order")


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    search_fields = ("name",)
    list_filter = ("country",)


@admin.register(TransportationExpense)
class TransportationExpenseAdmin(admin.ModelAdmin):
    list_display = ("trip", "category", "amount_requested", "currency", "operational_status")
    list_filter = ("category", "operational_status")
