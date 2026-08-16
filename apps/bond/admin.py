from django.contrib import admin
from apps.bond.models import (
    BondAccount, InBondFile, ChassisUnit, ExBondFile, BondExtension, BondInvoice, BondPaymentHistory,
)


@admin.register(BondAccount)
class BondAccountAdmin(admin.ModelAdmin):
    list_display = ("account_number", "bond_type", "current_balance", "status")
    list_filter = ("bond_type", "status")


@admin.register(InBondFile)
class InBondFileAdmin(admin.ModelAdmin):
    list_display = ("reference_number", "client", "close_status", "chassis_count", "status")
    list_filter = ("close_status", "location", "status")
    search_fields = ("reference_number", "bl_number", "tansad_number")


@admin.register(ChassisUnit)
class ChassisUnitAdmin(admin.ModelAdmin):
    list_display = ("chassis_number", "inbond_file", "released", "exited", "status")
    list_filter = ("released", "exited", "status")


@admin.register(ExBondFile)
class ExBondFileAdmin(admin.ModelAdmin):
    list_display = ("inbond_file", "pad_number", "released_date", "status")


@admin.register(BondExtension)
class BondExtensionAdmin(admin.ModelAdmin):
    list_display = ("inbond_file", "extension_number", "extension_status", "status")
    list_filter = ("extension_status",)


@admin.register(BondInvoice)
class BondInvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "inbond_file", "cycle_start", "cycle_end", "amount", "payment_status")
    list_filter = ("payment_status",)


@admin.register(BondPaymentHistory)
class BondPaymentHistoryAdmin(admin.ModelAdmin):
    list_display = ("invoice", "amount_paid", "payment_method", "payment_date")
