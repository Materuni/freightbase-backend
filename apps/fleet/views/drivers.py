from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import Driver
from apps.fleet.serializers import DriverSerializer


class DriverViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = DriverSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return Driver.internal.all()

    @action(detail=False, methods=["get"])
    def available(self, request):
        queryset = self.get_queryset().filter(driver_status="available", status="active")
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
