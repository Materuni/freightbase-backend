from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.fleet.models import VehicleInsurance
from apps.fleet.serializers import VehicleInsuranceSerializer


class VehicleInsuranceViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Create/update gated to an MD/HOD-equivalent, per phases.md's explicit
    instruction for this model (unlike Fine/Service/Note, whose create
    actions stay on the general IsTenantMember gate)."""

    serializer_class = VehicleInsuranceSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle", "insurance_type", "is_paid"]

    def get_queryset(self):
        return VehicleInsurance.internal.select_related("vehicle")

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy", "mark_paid"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def mark_paid(self, request, pk=None):
        insurance = self.get_object()
        insurance.mark_paid()
        return Response(self.get_serializer(insurance).data)

    @action(detail=False, methods=["get"])
    def expiring(self, request):
        """Insurance records expiring within 90 days or already expired --
        the compliance-visibility list this phase exists to provide."""
        from datetime import date, timedelta
        cutoff = date.today() + timedelta(days=90)
        queryset = self.get_queryset().filter(insurance_expiry_date__lte=cutoff)
        return Response(self.get_serializer(queryset, many=True).data)
