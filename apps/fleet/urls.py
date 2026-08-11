from rest_framework.routers import DefaultRouter
from apps.fleet.views.vehicles import VehicleViewSet
from apps.fleet.views.drivers import DriverViewSet
from apps.fleet.views.vehicle_insurance import VehicleInsuranceViewSet
from apps.fleet.views.vehicle_fine import VehicleFineViewSet
from apps.fleet.views.service_type import ServiceTypeViewSet
from apps.fleet.views.vehicle_service import VehicleServiceViewSet
from apps.fleet.views.vehicle_note import VehicleNoteViewSet

app_name = "fleet"
router = DefaultRouter()
router.register("vehicles", VehicleViewSet, basename="vehicle")
router.register("drivers", DriverViewSet, basename="driver")
router.register("vehicle-insurances", VehicleInsuranceViewSet, basename="vehicle_insurance")
router.register("vehicle-fines", VehicleFineViewSet, basename="vehicle_fine")
router.register("service-types", ServiceTypeViewSet, basename="service_type")
router.register("vehicle-services", VehicleServiceViewSet, basename="vehicle_service")
router.register("vehicle-notes", VehicleNoteViewSet, basename="vehicle_note")
urlpatterns = router.urls
