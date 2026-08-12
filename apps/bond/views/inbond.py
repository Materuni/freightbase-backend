from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import InBondFile
from apps.bond.serializers import BondInvoiceSerializer, InBondFileSerializer
from apps.bond.services.invoice_service import BondInvoiceService


class InBondFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InBondFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["client", "close_status", "location"]
    search_fields = ["reference_number", "bl_number", "tansad_number"]

    def get_queryset(self):
        return InBondFile.internal.select_related("client", "trip", "bond_account")

    @action(detail=True, methods=["post"], url_path="generate-due-invoice")
    def generate_due_invoice(self, request, pk=None):
        bond = self.get_object()
        invoice, created = BondInvoiceService.generate_due_cycle_invoice(bond, user=request.user)
        if not invoice:
            return Response({"detail": "No due invoice cycle available for this bond."}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(
            {"created": created, "invoice": BondInvoiceSerializer(invoice).data},
            status=http_status.HTTP_201_CREATED if created else http_status.HTTP_200_OK,
        )
