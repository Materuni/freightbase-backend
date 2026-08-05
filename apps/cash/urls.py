from rest_framework.routers import DefaultRouter
from apps.cash.views import (
    RequestCategoryViewSet, ServiceProviderViewSet, ShippingLineViewSet,
    CashRequestViewSet, ContainerDepositViewSet,
)

app_name = "cash"
router = DefaultRouter()
router.register("cash-categories", RequestCategoryViewSet, basename="cash_category")
router.register("cash-service-providers", ServiceProviderViewSet, basename="cash_service_provider")
router.register("shipping-lines", ShippingLineViewSet, basename="shipping_line")
router.register("cash-requests", CashRequestViewSet, basename="cash_request")
router.register("container-deposits", ContainerDepositViewSet, basename="container_deposit")
urlpatterns = router.urls
