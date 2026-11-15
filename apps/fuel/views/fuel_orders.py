from django.db.models import Count, Sum
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.cash.models import CashSystemConfiguration
from apps.cash.permissions import can_approve_at_level, is_eligible_approver
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.filters import FuelOrderFilter
from apps.fuel.models import FuelOrder
from apps.fuel.permissions import can_manage_fuel_orders
from apps.fuel.serializers import FuelOrderSerializer


class FuelOrderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelOrderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = FuelOrderFilter
    # Found by its own number, the trip or file it is for, the client, the truck or the provider.
    search_fields = [
        "order_number", "reference_code", "trip__reference", "clearance_file__file_ref",
        "trip__client__name", "clearance_file__client__name", "vehicle__plate_number",
        "truck_assignment__vehicle__plate_number", "office_asset__name", "provider__name",
    ]

    def get_queryset(self):
        return (
            FuelOrder.internal.select_related(
                "vehicle", "provider", "station", "requested_by", "approved_by", "issued_by", "office_asset",
                "trip__client", "clearance_file__client",
                "truck_assignment__vehicle", "truck_assignment__trailer", "truck_assignment__driver",
            )
            .prefetch_related(
                "approvals__approver", "trip__truck_assignments__vehicle", "trip__truck_assignments__trailer",
            )
            .order_by("-created_at")
        )

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "request": self.request}

    def _fresh(self, order):
        """The order re-read after an action, so its approval steps (prefetched
        before the action ran) include the decision just made."""
        return self.get_serializer(self.get_queryset().get(pk=order.pk)).data

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Decide the order's current pending level. Level-aware, mirrors
        CashRequestViewSet.approve() exactly, reusing the same tenant
        approval config."""
        order = self.get_object()
        level = order.next_required_level()
        if level is None:
            return Response({"detail": "This order is not pending approval."}, status=http_status.HTTP_400_BAD_REQUEST)

        config = CashSystemConfiguration.get_or_create_default()
        if not can_approve_at_level(request, config, level):
            return Response({"detail": f"You are not eligible to approve at level {level}."}, status=http_status.HTTP_403_FORBIDDEN)

        try:
            order.record_approval_decision(
                level=level, decided_by=request.user, status="approved",
                approved_liters=request.data.get("liters_approved"), notes=request.data.get("notes", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self._fresh(order))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        order = self.get_object()
        level = order.next_required_level()
        if level is None:
            return Response({"detail": "This order is not pending approval."}, status=http_status.HTTP_400_BAD_REQUEST)

        config = CashSystemConfiguration.get_or_create_default()
        if not can_approve_at_level(request, config, level):
            return Response({"detail": f"You are not eligible to reject at level {level}."}, status=http_status.HTTP_403_FORBIDDEN)

        try:
            order.record_approval_decision(level=level, decided_by=request.user, status="rejected", notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self._fresh(order))

    @action(detail=False, methods=["get"], url_path="by-approver")
    def by_approver(self, request):
        """The current user's pending approval queue -- mirrors
        CashRequestViewSet.by_approver exactly."""
        config = CashSystemConfiguration.get_or_create_default()
        if not is_eligible_approver(request, config):
            return Response([])
        pending = self.get_queryset().filter(order_status="pending")
        queue = [o for o in pending if can_approve_at_level(request, config, o.next_required_level())]
        return Response(self.get_serializer(queue, many=True).data)

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        if not can_manage_fuel_orders(request):
            return Response({"detail": "Only Owner/Admin, HOD, or Finance can issue fuel orders."}, status=http_status.HTTP_403_FORBIDDEN)
        order = self.get_object()
        try:
            order.issue(issued_by=request.user, liters_issued=request.data.get("liters_issued"), notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self._fresh(order))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        if not can_manage_fuel_orders(request):
            return Response({"detail": "Only Owner/Admin, HOD, or Finance can cancel fuel orders."}, status=http_status.HTTP_403_FORBIDDEN)
        order = self.get_object()
        try:
            order.cancel(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self._fresh(order))

    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Stats grouped by provider -- mirrors CashRequestViewSet.stats's shape."""
        qs = self.filter_queryset(self.get_queryset()).order_by()
        overall = qs.aggregate(total_orders=Count("id"), total_liters=Sum("liters_requested"), total_cost=Sum("total_cost"))
        by_status = list(qs.values("order_status").annotate(count=Count("id"), total_liters=Sum("liters_requested")))
        by_provider = list(
            qs.values("provider__name").annotate(count=Count("id"), total_liters=Sum("liters_requested"), total_cost=Sum("total_cost"))
            .order_by("-count")
        )
        return Response({"overall": overall, "by_status": by_status, "by_provider": by_provider})
