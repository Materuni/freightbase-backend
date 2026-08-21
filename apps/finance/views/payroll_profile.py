from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import Membership
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import PayrollProfile
from apps.finance.permissions import is_accountant, is_management
from apps.finance.serializers.payroll_profile import PayrollProfileSerializer, PayrollProfileUpsertSerializer

_BULK_LIMIT = 500


class PayrollProfileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = PayrollProfileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["employee", "currency", "payment_method"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    pagination_class = None

    def get_queryset(self):
        return PayrollProfile.internal.select_related("employee")

    def _check_finance_or_management(self, request):
        if not (is_accountant(request) or is_management(request)):
            self.permission_denied(request, message="Only Finance or Management can edit payroll profiles.")

    def perform_create(self, serializer):
        self._check_finance_or_management(self.request)
        serializer.save()

    def perform_update(self, serializer):
        self._check_finance_or_management(self.request)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_finance_or_management(self.request)
        super().perform_destroy(instance)

    @action(detail=False, methods=["get"])
    def mine(self, request):
        profile = self.get_queryset().filter(employee=request.user).first()
        if not profile:
            return Response({"detail": "No payroll profile."}, status=404)
        return Response(self.get_serializer(profile).data)

    @action(detail=False, methods=["post"], url_path="bulk-upsert")
    def bulk_upsert(self, request):
        """Create or update many payroll profiles in one request.

        Body: ``{"profiles": [{employee, base_salary, currency, payment_method, account_number}, ...]}``.
        Finance-or-Management only. Atomic: one invalid row rejects the batch.
        """
        self._check_finance_or_management(request)
        rows = request.data.get("profiles")
        if not isinstance(rows, list) or not rows:
            return Response({"detail": "profiles must be a non-empty list."}, status=http_status.HTTP_400_BAD_REQUEST)
        if len(rows) > _BULK_LIMIT:
            return Response(
                {"detail": f"At most {_BULK_LIMIT} profiles per request."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        serializer = PayrollProfileUpsertSerializer(data=rows, many=True)
        serializer.is_valid(raise_exception=True)
        items = serializer.validated_data
        employee_ids = [item["employee"].id for item in items]
        if len(employee_ids) != len(set(employee_ids)):
            return Response({"detail": "Duplicate employee in profiles list."}, status=http_status.HTTP_400_BAD_REQUEST)

        tenant = getattr(request, "tenant", None)
        member_ids = set(
            Membership.objects.filter(tenant=tenant, status="active", user_id__in=employee_ids)
            .values_list("user_id", flat=True)
        )
        missing = [str(eid) for eid in employee_ids if eid not in member_ids]
        if missing:
            return Response(
                {"detail": "Every employee must be an active member of this workspace.", "employee_ids": missing},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        created = updated = 0
        saved = []
        with transaction.atomic():
            for item in items:
                obj, was_created = PayrollProfile.all_objects.update_or_create(
                    employee=item["employee"],
                    defaults={
                        "base_salary": item["base_salary"],
                        "currency": item.get("currency", "TZS"),
                        "payment_method": item.get("payment_method", "bank"),
                        "account_number": item.get("account_number", ""),
                        "status": "active",
                        "deleted_at": None,
                    },
                )
                created += int(was_created)
                updated += int(not was_created)
                saved.append(obj)

        return Response(
            {
                "created": created,
                "updated": updated,
                "profiles": PayrollProfileSerializer(saved, many=True).data,
            }
        )
