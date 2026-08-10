from rest_framework.routers import DefaultRouter
from apps.operations.views.clearance_files import ClearanceFileViewSet
from apps.operations.views.clearance_workflow import (
    ClearanceWorkflowTypeViewSet, ClearanceStageViewSet, ClearanceStatusEventViewSet,
)
from apps.operations.views.trips import TripViewSet, TruckAssignmentViewSet

app_name = "operations"
router = DefaultRouter()
router.register("clearance-files", ClearanceFileViewSet, basename="clearance_file")
router.register("clearance-workflow-types", ClearanceWorkflowTypeViewSet, basename="clearance_workflow_type")
router.register("clearance-stages", ClearanceStageViewSet, basename="clearance_stage")
router.register("clearance-status-events", ClearanceStatusEventViewSet, basename="clearance_status_event")
router.register("trips", TripViewSet, basename="trip")
router.register("truck-assignments", TruckAssignmentViewSet, basename="truck_assignment")
urlpatterns = router.urls
