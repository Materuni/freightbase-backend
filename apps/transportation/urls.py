from rest_framework.routers import DefaultRouter
from apps.transportation.views.trips import TripViewSet, TruckAssignmentViewSet

app_name = "transportation"
router = DefaultRouter()
router.register("trips", TripViewSet, basename="trip")
router.register("truck-assignments", TruckAssignmentViewSet, basename="truck_assignment")
urlpatterns = router.urls
