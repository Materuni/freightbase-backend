from rest_framework.routers import DefaultRouter
from apps.fuel.views.providers import FuelProviderViewSet
from apps.fuel.views.settlement_ledger import SettlementLedgerEntryViewSet
from apps.fuel.views.stations import FuelStationViewSet
from apps.fuel.views.fuel_orders import FuelOrderViewSet

app_name = "fuel"
router = DefaultRouter()
router.register("providers", FuelProviderViewSet, basename="provider")
router.register("stations", FuelStationViewSet, basename="station")
router.register("fuel-orders", FuelOrderViewSet, basename="fuel_order")
router.register("settlement-ledger-entries", SettlementLedgerEntryViewSet, basename="settlement-ledger-entry")
urlpatterns = router.urls
