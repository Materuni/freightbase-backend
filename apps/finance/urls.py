from rest_framework.routers import DefaultRouter
from apps.finance.views.invoices import InvoiceViewSet
from apps.finance.views.invoice_line_item import InvoiceLineItemViewSet
from apps.finance.views.payments import PaymentViewSet
from apps.finance.views.salary import SalaryViewSet, SalaryBulkPaymentBatchViewSet

app_name = "finance"
router = DefaultRouter()
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("invoice-line-items", InvoiceLineItemViewSet, basename="invoice-line-item")
router.register("payments", PaymentViewSet, basename="payment")
router.register("salaries", SalaryViewSet, basename="salary")
router.register("salary-bulk-payment-batches", SalaryBulkPaymentBatchViewSet, basename="salary-bulk-payment-batch")
urlpatterns = router.urls
