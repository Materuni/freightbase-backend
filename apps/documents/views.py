from django.contrib.contenttypes.models import ContentType
from django.http import FileResponse
from rest_framework import viewsets
from rest_framework.decorators import action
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

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        doc = self.get_object()
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.original_filename)
