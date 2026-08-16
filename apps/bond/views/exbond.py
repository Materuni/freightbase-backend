from django.db import transaction
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import ExBondFile
from apps.bond.serializers import ExBondFileSerializer


class ExBondFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ExBondFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["inbond_file"]

    def get_queryset(self):
        return ExBondFile.internal.select_related("inbond_file")

    @action(detail=True, methods=["post"], url_path="update-chassis-status")
    def update_chassis_status(self, request, pk=None):
        """Bulk release and/or exit chassis on this ex-bond. Release is
        applied first; exit may include chassis also listed for release in
        the same request. Matches Thosmamis's `update_exbond_chassis_status`
        guard set, placed as a detail action on ExBondFileViewSet rather
        than nested under InBondFileViewSet's URL -- a routing adaptation
        to this codebase's flat-viewset convention, not a behavior change
        (see rules.md)."""
        exbond = self.get_object()
        if exbond.inbond_file.close_status == "closed":
            return Response({"detail": "Cannot update chassis on a closed bond file."}, status=http_status.HTTP_400_BAD_REQUEST)

        release_ids = list(set(request.data.get("release_chassis_ids") or []))
        exit_ids = list(set(request.data.get("exit_chassis_ids") or []))
        if not release_ids and not exit_ids:
            return Response(
                {"detail": "Provide at least one chassis in release_chassis_ids or exit_chassis_ids."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        release_ids_set = set(release_ids)
        for exit_id in exit_ids:
            chassis = exbond.chassis_units.filter(pk=exit_id, status="active", cleared=True, exited=False).first()
            if not chassis:
                return Response(
                    {"detail": f"Invalid exit id {exit_id}: must be active, cleared, on this exbond, and not already exited."},
                    status=http_status.HTTP_400_BAD_REQUEST,
                )
            if not chassis.released and exit_id not in release_ids_set:
                return Response(
                    {"detail": "Chassis must be released before exit, or include it in release_chassis_ids in the same request."},
                    status=http_status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            if release_ids:
                release_qs = exbond.chassis_units.filter(pk__in=release_ids, status="active", cleared=True, released=False)
                if release_qs.count() != len(release_ids):
                    return Response(
                        {"detail": "Invalid release list: each id must be active, cleared, on this exbond, and not already released."},
                        status=http_status.HTTP_400_BAD_REQUEST,
                    )
                for chassis in release_qs:
                    chassis.mark_released()

            if exit_ids:
                exit_qs = exbond.chassis_units.filter(pk__in=exit_ids, status="active", cleared=True, released=True, exited=False)
                if exit_qs.count() != len(exit_ids):
                    return Response(
                        {"detail": "Invalid exit list: each id must be active, cleared, released, on this exbond, and not already exited."},
                        status=http_status.HTTP_400_BAD_REQUEST,
                    )
                for chassis in exit_qs:
                    chassis.mark_exited()

        exbond.refresh_from_db()
        return Response(ExBondFileSerializer(exbond).data)
