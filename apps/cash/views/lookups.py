from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.cash.models import RequestCategory, ServiceProvider, ShippingLine
from apps.cash.serializers import RequestCategorySerializer, ServiceProviderSerializer, ShippingLineSerializer


class RequestCategoryViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = RequestCategorySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return RequestCategory.internal.all()


class ServiceProviderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ServiceProviderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ServiceProvider.internal.all()


class ShippingLineViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ShippingLineSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ShippingLine.internal.all()
