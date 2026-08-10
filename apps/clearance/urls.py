from rest_framework.routers import DefaultRouter
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.clearance.views.clearance_workflow import (
    ClearanceWorkflowTypeViewSet, ClearanceStageViewSet, ClearanceStatusEventViewSet,
)

app_name = "clearance"
router = DefaultRouter()
router.register("clearance-files", ClearanceFileViewSet, basename="clearance_file")
router.register("clearance-workflow-types", ClearanceWorkflowTypeViewSet, basename="clearance_workflow_type")
router.register("clearance-stages", ClearanceStageViewSet, basename="clearance_stage")
router.register("clearance-status-events", ClearanceStatusEventViewSet, basename="clearance_status_event")
urlpatterns = router.urls
