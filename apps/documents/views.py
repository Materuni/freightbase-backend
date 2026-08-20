from django.contrib.contenttypes.models import ContentType
from django.http import FileResponse
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.documents.models import Document
from apps.documents.serializers import DocumentSerializer, DocumentUploadSerializer


class DocumentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsTenantMember]
    parser_classes = [MultiPartParser, FormParser]
    filterset_fields = ["document_type"]

    def get_serializer_class(self):
        return DocumentUploadSerializer if self.action == "create" else DocumentSerializer

    def get_queryset(self):
        qs = Document.internal.select_related("content_type", "uploaded_by")
        app_label, model_name, object_id = (
            self.request.query_params.get("app_label"),
            self.request.query_params.get("model_name"),
            self.request.query_params.get("object_id"),
        )
        if app_label and model_name:
            ct = ContentType.objects.filter(app_label=app_label, model=model_name.lower()).first()
            qs = qs.filter(content_type=ct) if ct else qs.none()
        if object_id:
            qs = qs.filter(object_id=object_id)
        return qs

    def perform_create(self, serializer):
        self._enforce_clearance_upload(serializer.validated_data)
        serializer.save()

    def _enforce_clearance_upload(self, data):
        ct = data.get("content_type")
        object_id = data.get("object_id")
        if not ct or ct.app_label != "clearance" or ct.model != "clearancefile" or not object_id:
            return
        from apps.clearance.models import ClearanceFile
        from apps.clearance.services.transfer_service import TransferService
        file = ClearanceFile.objects.filter(pk=object_id).first()
        if file is None or not TransferService.user_may_upload_clearance_documents(
            file, self.request.user, getattr(self.request, "tenant", None),
        ):
            raise PermissionDenied("Only the current file holder can upload documents.")

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        doc = self.get_object()
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.original_filename)
