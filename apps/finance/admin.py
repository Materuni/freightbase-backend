from django.contrib import admin
from apps.finance.models import Invoice, InvoiceLineItem, Payment, Salary, SalaryBulkPaymentBatch

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    search_fields = ("invoice_number",)
    list_filter = ("status", "invoice_status", "invoice_type")


@admin.register(InvoiceLineItem)
class InvoiceLineItemAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "method")


@admin.register(Salary)
class SalaryAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "approval_status", "payment_status", "year", "month")


@admin.register(SalaryBulkPaymentBatch)
class SalaryBulkPaymentBatchAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("currency", "payment_method")
