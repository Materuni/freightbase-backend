from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember, IsOwnerOrHOD
from apps.cash.models import RequestCategory, ServiceProvider, ShippingLine
from apps.cash.serializers import RequestCategorySerializer, ServiceProviderSerializer, ShippingLineSerializer


class RequestCategoryViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = RequestCategorySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return RequestCategory.internal.all()

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()


class ServiceProviderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ServiceProviderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ServiceProvider.internal.all()

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()


class ShippingLineViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ShippingLineSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ShippingLine.internal.all()
