from rest_framework.routers import DefaultRouter
from apps.operations.views.clearance_files import ClearanceFileViewSet
from apps.operations.views.trips import TripViewSet

app_name = "operations"
router = DefaultRouter()
router.register("clearance-files", ClearanceFileViewSet, basename="clearance_file")
router.register("trips", TripViewSet, basename="trip")
urlpatterns = router.urls
