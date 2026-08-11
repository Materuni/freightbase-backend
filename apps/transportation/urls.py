from rest_framework.routers import DefaultRouter
from apps.transportation.views.charges import TripAdditionalChargeViewSet
from apps.transportation.views.contract_terms import ContractTermTemplateViewSet, TripContractTermViewSet
from apps.transportation.views.destinations import DestinationViewSet
from apps.transportation.views.expenses import TransportationExpenseViewSet
from apps.transportation.views.payments import TripPaymentViewSet
from apps.transportation.views.trips import TripViewSet, TruckAssignmentViewSet

app_name = "transportation"
router = DefaultRouter()
router.register("trips", TripViewSet, basename="trip")
router.register("truck-assignments", TruckAssignmentViewSet, basename="truck_assignment")
router.register("trip-payments", TripPaymentViewSet, basename="trip-payment")
router.register("trip-additional-charges", TripAdditionalChargeViewSet, basename="trip-additional-charge")
router.register("contract-term-templates", ContractTermTemplateViewSet, basename="contract-term-template")
router.register("trip-contract-terms", TripContractTermViewSet, basename="trip-contract-term")
router.register("destinations", DestinationViewSet, basename="destination")
router.register("transportation-expenses", TransportationExpenseViewSet, basename="transportation-expense")
urlpatterns = router.urls
