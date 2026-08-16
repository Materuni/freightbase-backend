from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import DeductionPayment
from apps.finance.serializers import DeductionPaymentSerializer


class DeductionPaymentViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only -- created internally by Salary's deduction wiring, not
    via a direct create endpoint (matches Thosmamis: no view file exists
    for DeductionPayment at all, confirmed by searching the reference
    repo)."""

    serializer_class = DeductionPaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["fine", "employee", "salary"]

    def get_queryset(self):
        return DeductionPayment.internal.select_related("fine", "employee", "salary")
