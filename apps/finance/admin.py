from django.contrib import admin
from apps.finance.models import Invoice, Payment

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


