from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.permissions import IsTenantMember, IsOwnerOrHOD
from apps.cash.models import CashSystemConfiguration
from apps.cash.serializers import CashSystemConfigurationSerializer


class CashSystemConfigurationView(APIView):
    """The tenant's cash-request approval policy — a genuine per-tenant
    singleton (schema isolation gives this for free, see the model's
    docstring). GET is any tenant member; editing is Owner/Admin/HOD, same
    tier Module 1 gates branch management with."""

    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    @extend_schema(summary="Get cash-request approval policy", responses={200: CashSystemConfigurationSerializer})
    def get(self, request):
        config = CashSystemConfiguration.get_or_create_default()
        return Response(CashSystemConfigurationSerializer(config).data)

    @extend_schema(
        summary="Update cash-request approval policy",
        request=CashSystemConfigurationSerializer,
        responses={200: CashSystemConfigurationSerializer},
    )
    def patch(self, request):
        config = CashSystemConfiguration.get_or_create_default()
        serializer = CashSystemConfigurationSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
