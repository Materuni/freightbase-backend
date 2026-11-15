import django_filters
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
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


class ClearanceStatusManageView(TenantScopedMixin, APIView):
    """GET the status list grouped by name (any member); POST a new status or
    PATCH one (Owner/Admin/HOD, the same tier as other workspace lookups).
    Body: {name, departments: [...], original_name?}."""

    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_permissions(self):
        if self.request.method in ("POST", "PATCH"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    def get(self, request):
        from apps.clearance.services import status_catalog_manage as manage
        return Response({"departments": manage.DEPARTMENTS, "results": manage.grouped()})

    def post(self, request):
        return self._save(request, original_name=None, created=True)

    def patch(self, request):
        original = request.data.get("original_name")
        if not original:
            return Response({"detail": "original_name is required."}, status=400)
        return self._save(request, original_name=original, created=False)

    def _save(self, request, *, original_name, created):
        from apps.clearance.services import status_catalog_manage as manage
        try:
            row = manage.save(request.data.get("name"), request.data.get("departments"),
                              original_name=original_name, user=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(row, status=201 if created else 200)


class ClearanceStatusSwitchView(TenantScopedMixin, APIView):
    """POST {name, on: true|false}: switch a status off (kept on history, gone
    from the Update status list) or back on."""

    permission_classes = [IsAuthenticated, IsTenantMember, IsOwnerOrHOD]

    def post(self, request):
        from apps.clearance.services import status_catalog_manage as manage
        try:
            row = manage.switch(request.data.get("name"), bool(request.data.get("on")), user=request.user)
        except LookupError as exc:
            return Response({"detail": str(exc)}, status=404)
        return Response(row)
