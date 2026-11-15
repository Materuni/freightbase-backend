from django.http import HttpResponse
from django.db.models import OuterRef, Prefetch, Subquery
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import Membership, User
from apps.cash.models import CashRequest
from apps.clearance.filters import ClearanceFileFilter
from apps.clearance.models import (
    ClearanceFile, ClearanceFileCreationDocument, ClearanceOperationalStatusEvent,
    ClearanceWorkflowType, FileTransfer,
)
from apps.clearance.permissions import CanActOnClearanceFile
from apps.clearance.serializers import ClearanceFileDetailSerializer, ClearanceFileSerializer
from apps.clearance.serializers.clearance_operational_status import ClearanceOperationalStatusEventSerializer
from apps.clearance.serializers.file_transfer import FileTransferSerializer
from apps.clearance.services.clearance_operational_status_service import ClearanceOperationalStatusService
from apps.clearance.services.report_pdf import (
    clearance_certificate_lines, financial_report_lines, render_text_pdf,
)
from apps.clearance.services.transfer_service import TransferService, user_department
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.departments.models import Department


class ClearanceFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = ClearanceFileFilter
    search_fields = [
        "file_ref", "bl_number", "origin", "destination", "description",
        "client__name", "container_or_chasis", "client_invoice_number",
        "file_reference_pad", "file_reference_tansad",
    ]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ClearanceFileDetailSerializer
        return ClearanceFileSerializer

    def get_queryset(self):
        latest_status = ClearanceOperationalStatusEvent.objects.filter(
            file_id=OuterRef("pk"),
        ).order_by("-created_at").values("status__name")[:1]
        qs = ClearanceFile.internal.select_related(
            "client", "file_type", "clearance_sub_type", "workflow_type", "current_stage", "assigned_to",
        ).annotate(latest_clearance_status=Subquery(latest_status)).order_by("-created_at")
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                Prefetch(
                    "transfers",
                    queryset=FileTransfer.objects.select_related(
                        "from_user", "to_user", "from_department", "to_department",
                    ),
                ),
                Prefetch(
                    "operational_status_events",
                    queryset=ClearanceOperationalStatusEvent.objects.select_related("status", "changed_by"),
                ),
                Prefetch(
                    "creation_documents",
                    queryset=ClearanceFileCreationDocument.objects.select_related("uploaded_by"),
                ),
            )
        return qs

    def get_permissions(self):
        if self.action in (
            "start_workflow", "advance", "assign", "update_declaration_references",
            "record_status", "transfer", "submit",
        ):
            return [IsAuthenticated(), IsTenantMember(), CanActOnClearanceFile()]
        return super().get_permissions()

    def update(self, request, *args, **kwargs):
        file = self.get_object()
        last = TransferService.get_last_transfer(file)
        if last is not None:
            return Response(
                {"detail": "This file can only be edited before the first transfer."},
                status=403,
            )
        if not TransferService.user_may_edit_clearance_metadata(request.user, request.tenant):
            return Response(
                {"detail": "Only Declaration office users can edit this file before the first transfer."},
                status=403,
            )
        response = super().update(request, *args, **kwargs)
        if response.status_code < 300 and any(k in request.data for k in ("quotation_agreed", "agency_fee", "debt_note", "currency", "client")):
            from apps.finance.services.billing import sync_draft_quietly
            sync_draft_quietly("clearance", file.pk, user=request.user)
        return response

    @action(detail=True, methods=["post"])
    def start_workflow(self, request, pk=None):
        file = self.get_object()
        workflow_type = ClearanceWorkflowType.internal.filter(pk=request.data.get("workflow_type")).first()
        if not workflow_type:
            return Response({"detail": "Unknown workflow type."}, status=400)
        if not workflow_type.stages.filter(status="active").exists():
            return Response({"detail": "That workflow type has no stages configured yet."}, status=400)
        file.start_workflow(workflow_type, request.user)
        return Response(ClearanceFileDetailSerializer(file, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        file = self.get_object()
        if not file.current_stage:
            return Response({"detail": "This file has no active workflow to advance."}, status=400)
        file.advance_stage(request.user, notes=request.data.get("notes", ""))
        return Response(ClearanceFileDetailSerializer(file, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        user_id = request.data.get("user_id")
        m = Membership.objects.filter(tenant=request.tenant, user_id=user_id, status="active").first()
        if not m:
            return Response({"detail": "That user isn't an active member of this workspace."}, status=400)
        file = self.get_object()
        to_user = m.user
        to_department = user_department(to_user) or user_department(request.user)
        try:
            transfer = TransferService.create_transfer(
                file, request.user, to_user, to_department, tenant=request.tenant,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(FileTransferSerializer(transfer).data, status=201)

    @action(detail=True, methods=["patch"], url_path="declaration-references")
    def update_declaration_references(self, request, pk=None):
        file = self.get_object()
        has_pad = "file_reference_pad" in request.data
        has_tansad = "file_reference_tansad" in request.data
        if not has_pad and not has_tansad:
            return Response({"detail": "Provide file_reference_pad and/or file_reference_tansad."}, status=400)
        if not TransferService.user_may_update_declaration_refs(file, request.user, request.tenant):
            return Response(
                {"detail": "Only the current Declaration holder can update PAD and TANSAD."},
                status=403,
            )
        file.update_declaration_references(
            file_reference_pad=request.data.get("file_reference_pad") if has_pad else None,
            file_reference_tansad=request.data.get("file_reference_tansad") if has_tansad else None,
        )
        return Response(ClearanceFileDetailSerializer(file, context={"request": request}).data)

    FINANCIAL_FIELDS = ("currency", "quotation_agreed", "agency_fee", "debt_note", "dollar_rate")

    @action(detail=True, methods=["patch"], url_path="financials")
    def update_financials(self, request, pk=None):
        """Finance / owner / admin record the file's financial details at any
        stage (the general edit is Declaration-only, before the first transfer)."""
        file = self.get_object()
        if not TransferService.user_may_edit_financials(request.user, request.tenant):
            return Response({"detail": "Only Finance or a workspace admin can record financials."}, status=403)
        data = {k: request.data[k] for k in self.FINANCIAL_FIELDS if k in request.data}
        if not data:
            return Response({"detail": "Provide at least one of: " + ", ".join(self.FINANCIAL_FIELDS) + "."}, status=400)
        if data.get("dollar_rate") in ("", None):
            data["dollar_rate"] = None
        serializer = ClearanceFileSerializer(file, data=data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        # Invoices are made automatically: keep the file's draft in step.
        from apps.finance.services.billing import sync_draft_quietly
        sync_draft_quietly("clearance", file.pk, user=request.user)
        file.refresh_from_db()
        return Response(ClearanceFileDetailSerializer(file, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="status")
    def record_status(self, request, pk=None):
        file = self.get_object()
        status_id = request.data.get("status_id")
        if not status_id:
            return Response({"detail": "status_id is required."}, status=400)
        if TransferService.user_is_finance_hod(request.user, request.tenant) and not TransferService.file_history_touches_ops_or_finance(file):
            return Response(
                {"detail": "Finance HOD can update status only after the file has reached Operations or Finance."},
                status=403,
            )
        try:
            event = ClearanceOperationalStatusService.record_status(
                file, request.user, request.tenant,
                status_id=status_id,
                rejection_notes=request.data.get("rejection_notes"),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(ClearanceOperationalStatusEventSerializer(event).data, status=201)

    @action(detail=True, methods=["post"], url_path="transfer")
    def transfer(self, request, pk=None):
        file = self.get_object()
        to_user_id = request.data.get("to_user_id")
        if not to_user_id:
            return Response({"detail": "to_user_id is required."}, status=400)

        to_user = User.objects.filter(pk=to_user_id).first()
        if not to_user or not Membership.objects.filter(tenant=request.tenant, user=to_user, status="active").exists():
            return Response({"detail": "Invalid to_user_id."}, status=400)

        to_department = None
        to_department_id = request.data.get("to_department_id")
        if to_department_id:
            to_department = Department.internal.filter(pk=to_department_id).first()

        policy = TransferService.get_workflow_policy(file)
        last_transfer = TransferService.get_last_transfer(file)
        if (
            policy.get("skip_operations")
            and TransferService.user_is_declaration_hod(request.user, request.tenant)
            and last_transfer is not None
            and last_transfer.transfer_type != "Rejected"
        ):
            finance_dept = TransferService.get_department_for_lane("finance")
            if finance_dept:
                to_department = finance_dept

        if to_user.is_hod(request.tenant) and user_department(to_user):
            if to_department is None or (
                user_department(request.user)
                and to_department.id == user_department(request.user).id
                and user_department(to_user).id != user_department(request.user).id
            ):
                to_department = user_department(to_user)

        if to_department is None:
            to_department = user_department(to_user) or user_department(request.user)

        if TransferService.user_is_finance_hod(request.user, request.tenant) and not TransferService.file_history_touches_ops_or_finance(file):
            return Response(
                {"detail": "Finance HOD can transfer this file only after it has reached Operations or Finance."},
                status=403,
            )

        try:
            transfer = TransferService.create_transfer(
                file, request.user, to_user, to_department, tenant=request.tenant,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(FileTransferSerializer(transfer).data, status=201)

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        file = self.get_object()
        hod_id = request.data.get("to_user_id")
        try:
            transfer = TransferService.submit_to_hod(file, request.user, request.tenant, selected_hod_user_id=hod_id)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(FileTransferSerializer(transfer).data, status=201)

    def _pdf_response(self, content: bytes, filename: str, preview: bool):
        response = HttpResponse(content, content_type="application/pdf")
        disposition = "inline" if preview else "attachment"
        response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
        return response

    @action(detail=True, methods=["get"], url_path="clearance-report")
    def clearance_report(self, request, pk=None):
        file = self.get_object()
        preview = (request.query_params.get("action") or "download").lower() == "preview"
        pdf = render_text_pdf("Clearance Status Certificate", clearance_certificate_lines(file))
        return self._pdf_response(pdf, f"file-{file.file_number}-{file.file_year}_clearance.pdf", preview)

    @action(detail=True, methods=["get"], url_path="financial-report")
    def financial_report(self, request, pk=None):
        file = self.get_object()
        preview = (request.query_params.get("action") or "download").lower() == "preview"
        cash = list(
            CashRequest.objects.filter(clearance_file=file)
            .select_related("category")
            .order_by("-created_at")
        )
        pdf = render_text_pdf("Clearance Financial Report", financial_report_lines(file, cash))
        return self._pdf_response(pdf, f"file-{file.file_number}-{file.file_year}_financial.pdf", preview)

    @action(detail=False, methods=["post"], url_path="batch-report")
    def batch_report(self, request):
        preview = (request.query_params.get("action") or "download").lower() == "preview"
        ids = request.data.get("ids") or []
        qs = self.filter_queryset(self.get_queryset()).exclude(file_status="Delete")
        if ids:
            qs = qs.filter(id__in=ids)
        files = list(qs.order_by("-created_at")[:100])
        if not files:
            return Response({"detail": "No clearance files match the export."}, status=400)
        lines = []
        for f in files:
            lines.append("—" * 40)
            lines.extend(clearance_certificate_lines(f))
            lines.append("")
        pdf = render_text_pdf("Clearance Status Certificate (batch)", lines)
        return self._pdf_response(pdf, "clearance_status_batch.pdf", preview)
