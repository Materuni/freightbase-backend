from django.http import FileResponse
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.clearance.models import ClearanceFileCreationDocument
from apps.clearance.permissions import CanActOnClearanceFile
from apps.clearance.services.transfer_service import TransferService
from apps.clearance.serializers import ClearanceFileCreationDocumentSerializer


class ClearanceFileCreationDocumentViewSet(
    TenantScopedMixin, mixins.CreateModelMixin, mixins.ListModelMixin,
    mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    """Upload/list/delete documents captured at clearance file creation
    time. Matches Thosmamis's real, narrower permission shape for this
    endpoint (upload restricted to who may act on the file, not open to
    every tenant member the way plain document viewing is) by reusing the
    same `CanActOnClearanceFile` gate `update_declaration_references` uses
    -- Freightbase's `ClearanceFile` has no creator-tracking field to
    replicate Thosmamis's additional "or the file's original creator"
    pre-assignment allowance, so that carve-out isn't ported."""

    serializer_class = ClearanceFileCreationDocumentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["clearance_file"]

    def get_queryset(self):
        return ClearanceFileCreationDocument.objects.select_related("clearance_file", "uploaded_by")

    def _check_can_act_on_file(self, clearance_file):
        if CanActOnClearanceFile().has_object_permission(self.request, self, clearance_file):
            return
        # Creation window: the file's creator, or anyone who may create
        # clearance files, may attach intake documents before the first transfer.
        if TransferService.user_may_attach_creation_documents(
                clearance_file, self.request.user, getattr(self.request, "tenant", None)):
            return
        self.permission_denied(self.request)

    def perform_create(self, serializer):
        clearance_file = serializer.validated_data["clearance_file"]
        self._check_can_act_on_file(clearance_file)
        serializer.save(
            uploaded_by=self.request.user,
            original_filename=serializer.validated_data.get("original_filename") or serializer.validated_data["file"].name,
        )

    def perform_destroy(self, instance):
        self._check_can_act_on_file(instance.clearance_file)
        instance.delete()

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        doc = self.get_object()
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.original_filename)
