from rest_framework.routers import DefaultRouter
from apps.bond.views import (
    BondAccountViewSet, InBondFileViewSet, ChassisUnitViewSet,
    ExBondFileViewSet, BondExtensionViewSet, BondInvoiceViewSet,
)

app_name = "bond"
router = DefaultRouter()
router.register("bond-accounts", BondAccountViewSet, basename="bond_account")
router.register("in-bond-files", InBondFileViewSet, basename="inbond_file")
router.register("chassis-units", ChassisUnitViewSet, basename="chassis_unit")
router.register("ex-bond-files", ExBondFileViewSet, basename="exbond_file")
router.register("bond-extensions", BondExtensionViewSet, basename="bond_extension")
router.register("bond-invoices", BondInvoiceViewSet, basename="bond_invoice")
urlpatterns = router.urls
