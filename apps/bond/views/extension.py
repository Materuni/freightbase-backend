from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import BondExtension
from apps.bond.serializers import BondExtensionSerializer


class BondExtensionViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = BondExtensionSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["inbond_file", "extension_status"]

    def get_queryset(self):
        return BondExtension.internal.select_related("inbond_file")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        ext = self.get_object()
        ext.extension_status = "approved"
        ext.save(update_fields=["extension_status", "updated_at"])
        return Response(BondExtensionSerializer(ext).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        ext = self.get_object()
        ext.extension_status = "rejected"
        ext.save(update_fields=["extension_status", "updated_at"])
        return Response(BondExtensionSerializer(ext).data)
