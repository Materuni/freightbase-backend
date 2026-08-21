from django.contrib import admin
from apps.finance.models import (
    AdvanceSalaryRequest, DeductionPayment, Fine, Invoice, InvoiceLineItem,
    LeaveRequest, Loan, LoanPayment, Payment, PayrollProfile, Salary, SalaryBulkPaymentBatch,
)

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


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "final_approval_status", "payment_status", "repayment_status")


@admin.register(LoanPayment)
class LoanPaymentAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Fine)
class FineAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "payment_status", "deduction_status")


@admin.register(AdvanceSalaryRequest)
class AdvanceSalaryRequestAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "approval_status", "payment_status")


@admin.register(DeductionPayment)
class DeductionPaymentAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "approval_status", "payment_status")


@admin.register(PayrollProfile)
class PayrollProfileAdmin(admin.ModelAdmin):
    search_fields = ("employee__email", "account_number")
    list_filter = ("status", "currency", "payment_method")
