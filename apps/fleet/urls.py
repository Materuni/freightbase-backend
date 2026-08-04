from rest_framework.routers import DefaultRouter
from apps.fleet.views.vehicles import VehicleViewSet
from apps.fleet.views.drivers import DriverViewSet

app_name = "fleet"
router = DefaultRouter()
router.register("vehicles", VehicleViewSet, basename="vehicle")
router.register("drivers", DriverViewSet, basename="driver")
urlpatterns = router.urls
