from django.contrib import admin
from apps.cash.models import (
    RequestCategory, ServiceProvider, ShippingLine, CashSystemConfiguration,
    BulkPaymentBatch, CashRequest, RequestApproval, ContainerDeposit,
    ContainerDepositStatusHistory, DepositRollOver,
)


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


@admin.register(CashSystemConfiguration)
class CashSystemConfigurationAdmin(admin.ModelAdmin):
    list_display = ("approval_levels", "first_level_approver_role", "second_level_approver_role", "head_of_finance_can_pay", "default_currency")


@admin.register(RequestApproval)
class RequestApprovalAdmin(admin.ModelAdmin):
    list_display = ("cash_request", "level", "approver", "status", "decided_at")
    list_filter = ("level", "status")


@admin.register(ContainerDepositStatusHistory)
class ContainerDepositStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("container_deposit", "from_status", "to_status", "changed_by", "created_at")
    list_filter = ("to_status",)


@admin.register(DepositRollOver)
class DepositRollOverAdmin(admin.ModelAdmin):
    list_display = ("container_deposit", "clearance_file", "created_by", "created_at")


@admin.register(BulkPaymentBatch)
class BulkPaymentBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "branch", "currency", "total_charges", "processed_by", "cancelled_at", "created_at")
    list_filter = ("currency", "payment_method")
