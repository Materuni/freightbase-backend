from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import Driver
from apps.fleet.serializers import DriverSerializer


class DriverViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = DriverSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["driver_status", "status"]
    search_fields = ["full_name", "license_number", "phone"]

    def get_queryset(self):
        return Driver.internal.all()

    @action(detail=False, methods=["get"])
    def available(self, request):
        queryset = self.get_queryset().filter(driver_status="available", status="active")
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def license_expiring(self, request):
        """Drivers whose license is expired or expires within 30 days --
        matches Thosmamis's own get_driver_license_status() WARNING
        threshold. Visibility only; does not block trip assignment -- see
        Driver.is_available_for_trip()'s docstring for why."""
        from datetime import date, timedelta
        cutoff = date.today() + timedelta(days=30)
        queryset = self.get_queryset().filter(license_expiry_date__lte=cutoff, license_expiry_date__isnull=False)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
