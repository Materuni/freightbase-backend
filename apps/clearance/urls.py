from rest_framework.routers import DefaultRouter
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.clearance.views.clearance_workflow import (
    ClearanceWorkflowTypeViewSet, ClearanceStageViewSet, ClearanceStatusEventViewSet,
)
from apps.clearance.views.clearance_file_type import ClearanceFileTypeViewSet, ClearanceSubFileTypeViewSet
from apps.clearance.views.clearance_file_document import ClearanceFileCreationDocumentViewSet

app_name = "clearance"
router = DefaultRouter()
router.register("clearance-files", ClearanceFileViewSet, basename="clearance_file")
router.register("clearance-workflow-types", ClearanceWorkflowTypeViewSet, basename="clearance_workflow_type")
router.register("clearance-stages", ClearanceStageViewSet, basename="clearance_stage")
router.register("clearance-status-events", ClearanceStatusEventViewSet, basename="clearance_status_event")
router.register("clearance-file-types", ClearanceFileTypeViewSet, basename="clearance_file_type")
router.register("clearance-sub-file-types", ClearanceSubFileTypeViewSet, basename="clearance_sub_file_type")
router.register("clearance-file-creation-documents", ClearanceFileCreationDocumentViewSet, basename="clearance_file_creation_document")
urlpatterns = router.urls
