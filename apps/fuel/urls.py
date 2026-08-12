from rest_framework.routers import DefaultRouter
from apps.fuel.views.providers import FuelProviderViewSet
from apps.fuel.views.settlement_ledger import SettlementLedgerEntryViewSet
from apps.fuel.views.stations import FuelStationViewSet
from apps.fuel.views.fuel_orders import FuelOrderViewSet
from apps.fuel.views.truck_fuel import TruckFuelBalanceViewSet, TruckFuelTransactionViewSet
from apps.fuel.views.office_asset import OfficeAssetViewSet
from apps.fuel.views.price_snapshot import FuelPriceSnapshotViewSet

app_name = "fuel"
router = DefaultRouter()
router.register("providers", FuelProviderViewSet, basename="provider")
router.register("stations", FuelStationViewSet, basename="station")
router.register("fuel-orders", FuelOrderViewSet, basename="fuel_order")
router.register("settlement-ledger-entries", SettlementLedgerEntryViewSet, basename="settlement-ledger-entry")
router.register("truck-fuel-balances", TruckFuelBalanceViewSet, basename="truck-fuel-balance")
router.register("truck-fuel-transactions", TruckFuelTransactionViewSet, basename="truck-fuel-transaction")
router.register("office-assets", OfficeAssetViewSet, basename="office-asset")
router.register("price-snapshots", FuelPriceSnapshotViewSet, basename="price-snapshot")
urlpatterns = router.urls
