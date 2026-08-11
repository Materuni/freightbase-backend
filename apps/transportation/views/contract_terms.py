from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.transportation.models import ContractTermTemplate, TripContractTerm
from apps.transportation.permissions import can_manage_trip_financials
from apps.transportation.serializers import ContractTermTemplateSerializer, TripContractTermSerializer


class ContractTermTemplateViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Dashboard-editable default templates -- create/update/delete
    restricted to who may manage trip financials generally; read open to
    any tenant member (needed to populate a template picker)."""

    serializer_class = ContractTermTemplateSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["is_default"]

    def get_queryset(self):
        return ContractTermTemplate.internal.all()

    def _check_can_manage(self, request):
        if not can_manage_trip_financials(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can manage contract term templates.")

    def perform_create(self, serializer):
        self._check_can_manage(self.request)
        serializer.save()

    def perform_update(self, serializer):
        self._check_can_manage(self.request)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_can_manage(self.request)
        instance.soft_delete()


class TripContractTermViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripContractTermSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["trip"]

    def get_queryset(self):
        return TripContractTerm.internal.select_related("trip", "template")
