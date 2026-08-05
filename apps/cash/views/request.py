from decimal import Decimal, InvalidOperation

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.cash.models import CashRequest
from apps.cash.serializers import CashRequestSerializer


def _is_admin(request):
    from apps.accounts.models import Membership
    return Membership.objects.filter(
        user=request.user, tenant=request.tenant, role__in=["owner", "admin"], status="active"
    ).exists()


class CashRequestViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = CashRequestSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["approval_status", "payment_status", "category", "trip", "clearance_file"]
    search_fields = ["request_number", "description"]

    def get_queryset(self):
        return CashRequest.internal.select_related("category", "service_provider", "requested_by")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can approve cash requests."}, status=403)
        cr = self.get_object()
        amount = request.data.get("amount_approved")
        cr.approve(request.user, amount=amount, notes=request.data.get("notes", ""))
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can reject cash requests."}, status=403)
        cr = self.get_object()
        cr.reject(request.user, notes=request.data.get("notes", ""))
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def record_payment(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can record payments."}, status=403)
        cr = self.get_object()
        if cr.approval_status != "approved":
            return Response({"detail": "Approve the request before recording a payment."}, status=400)
        try:
            amount = Decimal(str(request.data.get("amount", "")))
        except InvalidOperation:
            return Response({"detail": "amount must be a valid number."}, status=400)
        if amount <= 0:
            return Response({"detail": "amount must be greater than zero."}, status=400)
        cr.record_payment(amount)
        return Response(CashRequestSerializer(cr).data)
