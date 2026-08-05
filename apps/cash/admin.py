from django.contrib import admin
from apps.cash.models import RequestCategory, ServiceProvider, ShippingLine, CashRequest, ContainerDeposit


@admin.register(RequestCategory)
class RequestCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "status")


@admin.register(ServiceProvider)
class ServiceProviderAdmin(admin.ModelAdmin):
    list_display = ("name", "status")


@admin.register(ShippingLine)
class ShippingLineAdmin(admin.ModelAdmin):
    list_display = ("name", "status")


@admin.register(CashRequest)
class CashRequestAdmin(admin.ModelAdmin):
    list_display = ("request_number", "requested_by", "amount_requested", "approval_status", "payment_status")
    list_filter = ("approval_status", "payment_status", "urgency")
    search_fields = ("request_number", "description")


@admin.register(ContainerDeposit)
class ContainerDepositAdmin(admin.ModelAdmin):
    list_display = ("shipping_line", "amount", "deposit_status")
    list_filter = ("deposit_status",)
