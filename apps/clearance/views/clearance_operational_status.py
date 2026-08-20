import django_filters
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.clearance.models import ClearanceStatusCatalog, ClearanceOperationalStatusEvent
from apps.clearance.serializers.clearance_operational_status import (
    ClearanceStatusCatalogSerializer,
    ClearanceOperationalStatusEventSerializer,
)


class ClearanceStatusCatalogFilter(django_filters.FilterSet):
    department_type = django_filters.CharFilter(field_name="department_type", lookup_expr="iexact")
    search = django_filters.CharFilter(field_name="name", lookup_expr="icontains")

    class Meta:
        model = ClearanceStatusCatalog
        fields = ["department_type"]


class ClearanceStatusCatalogViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ClearanceStatusCatalogSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_class = ClearanceStatusCatalogFilter

    def get_queryset(self):
        return ClearanceStatusCatalog.internal.all().order_by("sort_order", "name")


class ClearanceOperationalStatusEventViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ClearanceOperationalStatusEventSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["file"]

    def get_queryset(self):
        return ClearanceOperationalStatusEvent.objects.select_related("status", "changed_by")
