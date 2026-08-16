from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import OfficeAsset
from apps.fuel.serializers import OfficeAssetSerializer


class OfficeAssetViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = OfficeAssetSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["asset_type"]

    def get_queryset(self):
        return OfficeAsset.internal.all()
