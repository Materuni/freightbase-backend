from decimal import Decimal

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsOwnerOrHOD, IsTenantMember
from apps.finance.models import Salary, SalaryBulkPaymentBatch
from apps.finance.serializers import SalarySerializer, SalaryBulkPaymentBatchSerializer


class SalaryViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = SalarySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["employee", "month", "year", "approval_status", "payment_status"]

    def get_queryset(self):
        return Salary.internal.select_related("employee", "approved_by", "paid_by", "branch")

    def get_permissions(self):
        if self.action in ("approve", "reject", "bulk_approve"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        if self.action in ("pay", "bulk_pay", "cancel_payment", "recalculate_deductions", "generate_from_projected", "bulk_export_txt"):
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    @action(detail=False, methods=["get"])
    def mine(self, request):
        """The requesting user's own salary records, regardless of role --
        matches Thosmamis's `MySalariesView` (salary_views.py:288-296)."""
        salaries = self.get_queryset().filter(employee=request.user).order_by("-year", "-month")
        return Response(self.get_serializer(salaries, many=True).data)

    @action(detail=False, methods=["get"], url_path="my-deduction-estimate")
    def my_deduction_estimate(self, request):
        """A live estimate of what would be deducted from the requesting
        user's next salary run, computed from their real active loans/
        fines/advances. See Salary.estimate_deductions_for()'s docstring
        for why this is a real improvement over Thosmamis's own stub."""
        base_salary = request.query_params.get("base_salary")
        result = Salary.estimate_deductions_for(request.user, base_salary=base_salary)
        return Response({k: str(v) for k, v in result.items()})

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        salary = self.get_object()
        try:
            salary.approve(approved_by=request.user, notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(salary).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        salary = self.get_object()
        try:
            salary.reject(rejected_by=request.user, notes=request.data.get("notes", request.data.get("reason", "")))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(salary).data)

    @action(detail=False, methods=["post"], url_path="bulk-approve")
    def bulk_approve(self, request):
        salary_ids = request.data.get("salary_ids") or []
        if not salary_ids:
            return Response({"detail": "salary_ids is required and must not be empty."}, status=http_status.HTTP_400_BAD_REQUEST)
        salaries = Salary.internal.filter(id__in=salary_ids, approval_status="pending")
        updated = []
        for salary in salaries:
            salary.approve(approved_by=request.user, notes=request.data.get("notes", ""))
            updated.append(salary)
        return Response({
            "approved_count": len(updated),
            "salaries": self.get_serializer(updated, many=True).data,
        })

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.branches.models import Branch

        salary = self.get_object()
        branch = Branch.internal.filter(pk=request.data.get("branch")).first()
        if not branch:
            return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)
        charges = request.data.get("transaction_charges")
        try:
            salary.process_payment(
                processed_by=request.user, branch=branch,
                payment_method=request.data.get("payment_method", "bank"),
                transaction_charges=Decimal(str(charges)) if charges is not None else None,
                idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
                reference_number=request.data.get("reference_number", ""),
                notes=request.data.get("notes", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(salary).data)

    @action(detail=True, methods=["post"], url_path="cancel-payment")
    def cancel_payment(self, request, pk=None):
        salary = self.get_object()
        try:
            salary.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(salary).data)

    @action(detail=False, methods=["post"], url_path="bulk-pay")
    def bulk_pay(self, request):
        from apps.branches.models import Branch

        salary_ids = request.data.get("salary_ids") or []
        if not salary_ids:
            return Response({"detail": "salary_ids is required and must not be empty."}, status=http_status.HTTP_400_BAD_REQUEST)
        branch = Branch.internal.filter(pk=request.data.get("branch")).first()
        if not branch:
            return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)
        salaries = list(Salary.internal.filter(id__in=salary_ids))
        if len(salaries) != len(set(salary_ids)):
            return Response({"detail": "One or more salary_ids not found."}, status=http_status.HTTP_400_BAD_REQUEST)

        charges = request.data.get("total_charges")
        try:
            batch = SalaryBulkPaymentBatch.pay(
                salaries=salaries, branch=branch, processed_by=request.user,
                payment_method=request.data.get("payment_method", "bank"),
                total_charges=Decimal(str(charges)) if charges is not None else None,
                reference_number=request.data.get("reference_number", ""),
                notes=request.data.get("notes", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(SalaryBulkPaymentBatchSerializer(batch).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="recalculate-deductions")
    def recalculate_deductions(self, request, pk=None):
        salary = self.get_object()
        if salary.payment_status == "paid":
            return Response({"detail": "Cannot recalculate deductions on a paid salary."}, status=http_status.HTTP_400_BAD_REQUEST)
        salary.recalculate_deductions()
        return Response(self.get_serializer(salary).data)

    @action(detail=False, methods=["get"], url_path="projected-eom")
    def projected_eom(self, request):
        from apps.finance.services.projected_eom import build_projected_eom, parse_employee_ids, parse_month_year

        try:
            month, year = parse_month_year(request.query_params)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        employee_ids = parse_employee_ids(request.query_params.getlist("employee_ids") or request.query_params.get("employee_ids"))
        return Response(build_projected_eom(month, year, employee_ids or None))

    @action(detail=False, methods=["get"], url_path="projected-eom/preview")
    def projected_eom_preview(self, request):
        from django.http import HttpResponse

        from apps.finance.services.projected_eom import (
            build_projected_eom, parse_employee_ids, parse_month_year, render_projected_eom_pdf,
        )

        try:
            month, year = parse_month_year(request.query_params)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        employee_ids = parse_employee_ids(request.query_params.getlist("employee_ids") or request.query_params.get("employee_ids"))
        payload = build_projected_eom(month, year, employee_ids or None)
        try:
            pdf_bytes = render_projected_eom_pdf(payload)
        except ImportError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception as e:
            return Response({"detail": f"Failed to generate projected salaries PDF: {e}"}, status=http_status.HTTP_500_INTERNAL_SERVER_ERROR)
        filename = f"projected_salaries_{year}_{month:02d}.pdf"
        download = str(request.query_params.get("download", "false")).lower() == "true"
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        disposition = "attachment" if download else "inline"
        response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
        return response

    @action(detail=False, methods=["post"], url_path="generate-from-projected")
    def generate_from_projected(self, request):
        from apps.finance.services.projected_eom import (
            generate_salaries_from_projected, parse_employee_ids, parse_month_year, resolve_approver,
        )

        try:
            month, year = parse_month_year(request.data)
            employee_ids = parse_employee_ids(request.data.get("employee_ids"))
            approved_by = resolve_approver(request.data.get("approved_by_user_id"))
            result = generate_salaries_from_projected(
                month=month, year=year, employee_ids=employee_ids,
                generated_by=request.user, approved_by=approved_by,
                approval_notes=request.data.get("approval_notes", ""),
                tenant=request.tenant,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        status_code = http_status.HTTP_201_CREATED if result["created_count"] else http_status.HTTP_200_OK
        return Response(result, status=status_code)

    @action(detail=False, methods=["post"], url_path="bulk-export-txt")
    def bulk_export_txt(self, request):
        from django.http import HttpResponse

        from apps.finance.services.salary_bulk_txt import (
            SalaryBulkTxtError, build_salary_bulk_txt_content, filename_for, validate_and_load_salaries,
        )

        try:
            salaries = validate_and_load_salaries(request.data.get("salary_ids") or [])
        except SalaryBulkTxtError as e:
            payload = {"detail": str(e), **e.extra}
            return Response(payload, status=http_status.HTTP_400_BAD_REQUEST)
        content = build_salary_bulk_txt_content(salaries)
        response = HttpResponse(content, content_type="text/plain; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename_for(salaries)}"'
        return response


class SalaryBulkPaymentBatchViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = SalaryBulkPaymentBatchSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return SalaryBulkPaymentBatch.objects.select_related("branch", "processed_by")

    def get_permissions(self):
        if self.action == "cancel":
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        batch = self.get_object()
        try:
            batch.cancel(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(batch).data)
