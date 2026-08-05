from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.cash.models import ContainerDeposit
from apps.cash.serializers import ContainerDepositSerializer


class ContainerDepositViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ContainerDepositSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["shipping_line", "deposit_status"]

    def get_queryset(self):
        return ContainerDeposit.internal.select_related("shipping_line", "cash_request")

    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        deposit = self.get_object()
        deposit.mark_refunded()
        return Response(ContainerDepositSerializer(deposit).data)

    @action(detail=True, methods=["post"])
    def roll_over(self, request, pk=None):
        deposit = self.get_object()
        deposit.roll_over()
        return Response(ContainerDepositSerializer(deposit).data)
