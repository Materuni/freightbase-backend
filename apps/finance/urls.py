from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.finance.views.advance_salary import AdvanceSalaryRequestViewSet
from apps.finance.views.billing import (
    ClearanceMakeDraftsView, ClearanceMarkSentView, TransportMakeDraftsView, TransportMarkSentView,
    ClearanceBillingView, ClearanceMakeDraftView, TransportBillingView, TransportMakeDraftView,
)
from apps.finance.views.deduction_payment import DeductionPaymentViewSet
from apps.finance.views.exchange_rate import ExchangeRateSettingView
from apps.finance.views.fine import FineViewSet
from apps.finance.views.invoices import InvoiceViewSet
from apps.finance.views.invoice_line_item import InvoiceLineItemViewSet
from apps.finance.views.leave_request import LeaveRequestViewSet
from apps.finance.views.loan import LoanViewSet
from apps.finance.views.loan_payment import LoanPaymentViewSet
from apps.finance.views.payments import PaymentViewSet
from apps.finance.views.payroll_profile import PayrollProfileViewSet
from apps.finance.views.receipts import ClientReceiptViewSet
from apps.finance.views.salary import SalaryViewSet, SalaryBulkPaymentBatchViewSet

app_name = "finance"
router = DefaultRouter()
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("invoice-line-items", InvoiceLineItemViewSet, basename="invoice-line-item")
router.register("payments", PaymentViewSet, basename="payment")
router.register("client-receipts", ClientReceiptViewSet, basename="client-receipt")
router.register("salaries", SalaryViewSet, basename="salary")
router.register("salary-bulk-payment-batches", SalaryBulkPaymentBatchViewSet, basename="salary-bulk-payment-batch")
router.register("loans", LoanViewSet, basename="loan")
router.register("loan-payments", LoanPaymentViewSet, basename="loan-payment")
router.register("fines", FineViewSet, basename="fine")
router.register("advance-salary-requests", AdvanceSalaryRequestViewSet, basename="advance-salary-request")
router.register("deduction-payments", DeductionPaymentViewSet, basename="deduction-payment")
router.register("leave-requests", LeaveRequestViewSet, basename="leave-request")
router.register("payroll-profiles", PayrollProfileViewSet, basename="payroll-profile")
urlpatterns = router.urls + [
    path("exchange-rate-settings/", ExchangeRateSettingView.as_view(), name="exchange_rate_settings"),
    path("clearance-billing/", ClearanceBillingView.as_view(), name="clearance_billing"),
    path("clearance-billing/make-draft/", ClearanceMakeDraftView.as_view(), name="clearance_billing_make_draft"),
    path("clearance-billing/make-drafts/", ClearanceMakeDraftsView.as_view(), name="clearance_billing_make_drafts"),
    path("clearance-billing/mark-sent/", ClearanceMarkSentView.as_view(), name="clearance_billing_mark_sent"),
    path("transport-billing/", TransportBillingView.as_view(), name="transport_billing"),
    path("transport-billing/make-drafts/", TransportMakeDraftsView.as_view(), name="transport_billing_make_drafts"),
    path("transport-billing/mark-sent/", TransportMarkSentView.as_view(), name="transport_billing_mark_sent"),
    path("transport-billing/make-draft/", TransportMakeDraftView.as_view(), name="transport_billing_make_draft"),
]
