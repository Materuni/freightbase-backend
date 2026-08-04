from rest_framework.routers import DefaultRouter
from apps.finance.views.invoices import InvoiceViewSet
from apps.finance.views.payments import PaymentViewSet

app_name = "finance"
router = DefaultRouter()
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("payments", PaymentViewSet, basename="payment")
urlpatterns = router.urls
