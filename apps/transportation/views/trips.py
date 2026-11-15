from django.db.models import Prefetch
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.transportation.filters import TripFilter
from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.serializers import TripSerializer, TruckAssignmentSerializer
from apps.transportation.services import trip_lifecycle


class TripViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = TripFilter
    search_fields = ["reference", "origin", "destination"]

    def get_queryset(self):
        qs = Trip.internal.select_related("client", "vehicle", "driver", "fx_rates_updated_by").order_by("-created_at")
        if self.action != "list":
            return qs
        # The list shows each trip's trucks: one query for the page, not one
        # per row. Only here — an action that changes assignments and then
        # serializes the same object must read them fresh.
        return qs.prefetch_related(
            Prefetch(
                "truck_assignments",
                queryset=TruckAssignment.objects.exclude(assignment_status="cancelled")
                .select_related("vehicle", "trailer").order_by("created_at"),
                to_attr="live_assignments",
            ),
        )

    def get_permissions(self):
        if self.action == "cancel":
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    def _run_transition(self, fn, *args, **kwargs):
        trip = self.get_object()
        try:
            fn(trip, *args, **kwargs)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        trip.refresh_from_db()
        return Response(self.get_serializer(trip).data)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self._run_transition(trip_lifecycle.start_trip, user=request.user)

    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        return self._run_transition(trip_lifecycle.deliver_trip)

    @action(detail=True, methods=["post"], url_path="return")
    def mark_returning(self, request, pk=None):
        return self._run_transition(trip_lifecycle.mark_returning)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._run_transition(
            trip_lifecycle.complete_trip, user=request.user,
            force_complete=bool(request.data.get("force_complete")),
            override_reason=request.data.get("override_reason", ""),
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._run_transition(trip_lifecycle.cancel_trip, reason=request.data.get("reason", ""))

    @action(detail=True, methods=["get"], url_path="fuel-summary")
    def fuel_summary(self, request, pk=None):
        """Trip-level fuel summary: per-assignment totals plus a rolled-up
        trip total. See apps.fuel's TruckAssignment.get_trip_fuel_liters_summary()
        for what each figure means; the full multi-cause reconciliation
        diagnostics from Thosmamis are deliberately not ported here (see
        Module 6's rules.md) -- just the reconciliation-gap number."""
        from decimal import Decimal

        trip = self.get_object()
        rows = []
        totals = {"from_orders": Decimal("0.00"), "from_balance": Decimal("0.00"), "total_issued": Decimal("0.00"),
                   "consumed": Decimal("0.00"), "remaining_for_trip": Decimal("0.00"), "truck_current": Decimal("0.00")}
        for assignment in trip.truck_assignments.exclude(assignment_status="cancelled").select_related("vehicle", "driver"):
            s = assignment.get_trip_fuel_liters_summary()
            totals["from_orders"] += s["from_orders_liters"]
            totals["from_balance"] += s["from_balance_liters"]
            totals["total_issued"] += s["total_issued_liters"]
            totals["consumed"] += s["consumed_liters"]
            totals["remaining_for_trip"] += s["remaining_for_trip_liters"]
            totals["truck_current"] += s["truck_current_liters"]
            rows.append({
                "assignment_id": str(assignment.id),
                "vehicle_plate": assignment.vehicle.plate_number,
                "driver_name": assignment.driver.full_name,
                **{k: str(v) if isinstance(v, Decimal) else v for k, v in s.items()},
            })
        return Response({
            "trip_id": str(trip.id), "trip_reference": trip.reference,
            **{f"total_{k}_liters": str(v) for k, v in totals.items()},
            "assignments": rows,
        })

    @action(detail=True, methods=["post"], url_path="attribute-fuel-balance")
    def attribute_fuel_balance(self, request, pk=None):
        """Manually attribute carry-over truck fuel to this trip (ledger-only)
        for one assignment -- the same operation start_trip() runs
        automatically, exposed here for a late/re-attribution case."""
        trip = self.get_object()
        assignment_id = request.data.get("assignment")
        assignment = trip.truck_assignments.filter(pk=assignment_id).first() if assignment_id else trip.truck_assignments.first()
        if assignment is None:
            return Response({"detail": "No matching truck assignment on this trip."}, status=http_status.HTTP_400_BAD_REQUEST)

        liters = request.data.get("liters")
        try:
            txn = assignment.attribute_balance_to_trip(request.user, liters=liters, notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        if txn is None:
            return Response({"detail": "Nothing to attribute."}, status=http_status.HTTP_200_OK)
        return Response({"liters": str(txn.liters), "transaction_id": str(txn.id)}, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="recalculate-carryover")
    def recalculate_carryover(self, request, pk=None):
        """Re-derive carry-over fuel attribution for all active assignments after
        late checkpoint entry. Returns the refreshed fuel-summary payload."""
        trip = self.get_object()
        if trip.trip_status == "cancelled":
            return Response({"detail": "Cannot recalculate a cancelled trip."}, status=http_status.HTTP_400_BAD_REQUEST)

        recalculated = []
        for assignment in trip.truck_assignments.exclude(assignment_status="cancelled").select_related("vehicle", "driver"):
            txn = assignment.recalculate_balance_attribution(
                user=request.user,
                notes=request.data.get("notes", ""),
            )
            recalculated.append({
                "assignment_id": str(assignment.id),
                "vehicle_plate": assignment.vehicle.plate_number if assignment.vehicle_id else None,
                "new_carryover_liters": str(txn.liters) if txn else "0.00",
            })

        fuel_response = self.fuel_summary(request, pk=pk)
        return Response({
            "message": "Carry-over recalculated",
            "recalculated": recalculated,
            "summary": fuel_response.data,
        }, status=http_status.HTTP_200_OK)

    @action(detail=True, methods=["get"], url_path="financial-summary")
    def financial_summary(self, request, pk=None):
        from apps.transportation.services.trip_financial_summary import get_trip_financial_summary

        trip = self.get_object()
        return Response(get_trip_financial_summary(trip))


    # Invoices are made automatically: a trip's draft follows its quotation.
    def perform_create(self, serializer):
        trip = serializer.save()
        from apps.finance.services.billing import sync_draft_quietly
        sync_draft_quietly("transport", trip.pk, user=self.request.user)

    def perform_update(self, serializer):
        trip = serializer.save()
        from apps.finance.services.billing import sync_draft_quietly
        sync_draft_quietly("transport", trip.pk, user=self.request.user)


class TruckAssignmentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TruckAssignmentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["trip", "assignment_status"]

    def get_queryset(self):
        return TruckAssignment.objects.select_related("trip", "vehicle", "trailer", "driver")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            assignment = trip_lifecycle.create_assignment(
                trip=data["trip"],
                vehicle=data["vehicle"],
                driver=data["driver"],
                quotation_amount=data.get("quotation_amount", 0),
                trailer=data.get("trailer"),
                cargo_type=data.get("cargo_type", "loose"),
                cargo_weight=data.get("cargo_weight"),
                rate_per_tonne=data.get("rate_per_tonne"),
                cargo_description=data.get("cargo_description", ""),
                container_type=data.get("container_type", ""),
                container_number=data.get("container_number", ""),
                special_instructions=data.get("special_instructions", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(assignment).data, status=http_status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.assignment_status = "cancelled"
        instance.save(update_fields=["assignment_status", "updated_at"])
        trip_lifecycle.sync_vehicle_and_driver_status(instance)
        instance.delete()

    def perform_update(self, serializer):
        instance = self.get_object()
        old_trailer = instance.trailer
        assignment = serializer.save()
        trip_lifecycle.sync_vehicle_and_driver_status(assignment)
        if old_trailer and old_trailer.pk != (assignment.trailer_id or None):
            trip_lifecycle._apply_vehicle_status(old_trailer, assignment, None)
