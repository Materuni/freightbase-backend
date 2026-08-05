from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import BondAccount
from apps.bond.serializers import BondAccountSerializer


class BondAccountViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = BondAccountSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["bond_type"]

    def get_queryset(self):
        return BondAccount.internal.all()
