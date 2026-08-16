from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.cash.views import (
    RequestCategoryViewSet, ServiceProviderViewSet, ShippingLineViewSet,
    CashSystemConfigurationView, CashRequestViewSet, ContainerDepositViewSet,
    BulkPaymentBatchViewSet,
)

app_name = "cash"
router = DefaultRouter()
router.register("cash-categories", RequestCategoryViewSet, basename="cash_category")
router.register("cash-service-providers", ServiceProviderViewSet, basename="cash_service_provider")
router.register("shipping-lines", ShippingLineViewSet, basename="shipping_line")
router.register("cash-requests", CashRequestViewSet, basename="cash_request")
router.register("container-deposits", ContainerDepositViewSet, basename="container_deposit")
router.register("bulk-payment-batches", BulkPaymentBatchViewSet, basename="bulk_payment_batch")
urlpatterns = [
    path("cash-config/", CashSystemConfigurationView.as_view(), name="cash_config"),
] + router.urls
