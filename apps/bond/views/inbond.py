from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import ChassisUnit, ExBondFile, InBondFile
from apps.bond.serializers import BondInvoiceSerializer, ExBondFileSerializer, InBondFileSerializer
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

    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, pk=None):
        bond = self.get_object()
        if bond.close_status == "closed":
            return Response({"detail": "Bond is already closed."}, status=http_status.HTTP_400_BAD_REQUEST)
        if bond.chassis_units.filter(status="active", exited=False).exists():
            return Response(
                {"detail": "Cannot close the bond until every chassis on this file has exited."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )
        bond.close_status = "closed"
        bond.save(update_fields=["close_status", "updated_at"])
        return Response(self.get_serializer(bond).data)

    @action(detail=True, methods=["post"], url_path="create-exbond")
    def create_exbond(self, request, pk=None):
        """Assign a set of this bond's uncleared, unassigned chassis to a
        new ex-bond release. Matches Thosmamis's `create_exbond` guard set
        exactly: each chassis must be active, not yet cleared, and not
        already on another ex-bond."""
        bond = self.get_object()
        if bond.close_status == "closed":
            return Response({"detail": "Cannot create an exbond on a closed bond file."}, status=http_status.HTTP_400_BAD_REQUEST)

        raw_ids = request.data.get("chassis_ids")
        if not raw_ids:
            return Response({"detail": "chassis_ids is required (list of chassis primary keys)."}, status=http_status.HTTP_400_BAD_REQUEST)
        chassis_ids = list(set(raw_ids))

        chassis_qs = ChassisUnit.internal.filter(
            pk__in=chassis_ids, inbond_file=bond, status="active", cleared=False, exbond__isnull=True,
        )
        if chassis_qs.count() != len(chassis_ids):
            return Response(
                {"detail": "Some chassis are missing, not on this bond, already cleared, or assigned to an exbond."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            exbond = ExBondFile.objects.create(
                inbond_file=bond,
                pad_number=request.data.get("pad_number", ""),
                exbond_tansad_number=request.data.get("exbond_tansad_number", ""),
                exbond_tansad_date=request.data.get("exbond_tansad_date") or None,
                number_of_units=len(chassis_ids),
                released_date=request.data.get("released_date") or None,
            )
            for chassis in chassis_qs:
                chassis.exbond = exbond
                chassis.cleared = True
                chassis.save(update_fields=["exbond", "cleared", "updated_at"])

        return Response(ExBondFileSerializer(exbond).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="remove-chassis")
    def remove_chassis(self, request, pk=None):
        """Remove chassis added to this bond in error. Freightbase's
        `ChassisUnit.inbond_file` is a required direct FK (not Thosmamis's
        M2M), so "removing" a chassis means soft-deleting the row rather
        than unlinking it -- there's no other bond to reassign it to. See
        rules.md for this structural adaptation."""
        bond = self.get_object()
        if bond.close_status == "closed":
            return Response({"detail": "Cannot remove chassis from a closed bond file."}, status=http_status.HTTP_400_BAD_REQUEST)

        raw_ids = request.data.get("chassis_ids")
        if not raw_ids:
            return Response({"detail": "chassis_ids is required (list of chassis primary keys)."}, status=http_status.HTTP_400_BAD_REQUEST)
        chassis_ids = list(set(raw_ids))

        chassis_qs = ChassisUnit.internal.filter(
            pk__in=chassis_ids, inbond_file=bond, status="active", cleared=False,
            exbond__isnull=True, released=False, exited=False,
        )
        if chassis_qs.count() != len(chassis_ids):
            return Response(
                {"detail": "Some chassis cannot be removed (not on this bond, already cleared, released, or exited)."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        removed_ids = []
        with transaction.atomic():
            for chassis in chassis_qs:
                chassis.status = "deleted"
                chassis.save(update_fields=["status", "updated_at"])
                removed_ids.append(str(chassis.id))
            bond.refresh_from_db()
            bond.number_of_units = bond.chassis_units.filter(status="active").count()
            bond.save(update_fields=["number_of_units", "updated_at"])

        return Response({"removed_ids": removed_ids})
