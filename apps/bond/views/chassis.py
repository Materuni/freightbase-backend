from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import ChassisUnit
from apps.bond.serializers import ChassisUnitSerializer


class ChassisUnitViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ChassisUnitSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["inbond_file", "released", "exited"]

    def get_queryset(self):
        return ChassisUnit.internal.select_related("inbond_file")

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        unit = self.get_object()
        unit.mark_released()
        return Response(ChassisUnitSerializer(unit).data)

    @action(detail=True, methods=["post"])
    def exit(self, request, pk=None):
        unit = self.get_object()
        if not unit.released:
            return Response({"detail": "Release the unit from the bond before marking it exited."}, status=400)
        unit.mark_exited()
        return Response(ChassisUnitSerializer(unit).data)
