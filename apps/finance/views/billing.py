from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.mixins import TenantScopedMixin
from apps.core.pagination import StandardPageNumberPagination
from apps.core.permissions import IsFinance, IsOwnerOrHOD, IsTenantMember
from apps.finance.serializers import InvoiceSerializer
from apps.finance.services import billing


class IsFinanceOrOwnerOrHOD(BasePermission):
    """Who may raise an invoice from a billing page: Finance (they bill),
    or Owner/Admin/HOD (they already send and cancel invoices)."""

    def has_permission(self, request, view):
        return IsFinance().has_permission(request, view) or IsOwnerOrHOD().has_permission(request, view)


_LIST_PARAMETERS = [
    OpenApiParameter("tab", str, description="to_invoice (default) | no_financials | draft | owed | overdue | paid | invoices"),
    OpenApiParameter("status", str, description="Invoices tab only: draft | unpaid | part_paid | overdue | paid | owed"),
    OpenApiParameter("year", str, description="The file's / trip's year; defaults to this year; 'all' for every year."),
    OpenApiParameter("client", str), OpenApiParameter("currency", str), OpenApiParameter("search", str),
    OpenApiParameter("from", str, description="Invoice date from (invoice tabs)."),
    OpenApiParameter("to", str, description="Invoice date to (invoice tabs)."),
    OpenApiParameter("page", int), OpenApiParameter("page_size", int),
]


class _BillingListView(TenantScopedMixin, APIView):
    kind = None
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        params = request.query_params
        tab = params.get("tab") or billing.SOURCE_TAB
        if tab not in billing.TABS:
            return Response({"detail": f"Unknown tab. Use one of: {', '.join(billing.TABS)}."},
                            status=status.HTTP_400_BAD_REQUEST)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(billing.queryset(self.kind, tab, params), request, view=self)
        return Response({
            "tab": tab,
            "counts": billing.counts(self.kind, params),
            "summary": billing.summary(self.kind, params),
            "count": paginator.page.paginator.count,
            "next": paginator.get_next_link(),
            "previous": paginator.get_previous_link(),
            "results": billing.serialize_page(self.kind, tab, page),
        })


class _MakeDraftView(TenantScopedMixin, APIView):
    kind = None
    source_field = None
    permission_classes = [IsAuthenticated, IsTenantMember, IsFinanceOrOwnerOrHOD]

    def post(self, request):
        source_id = request.data.get(self.source_field)
        if not source_id:
            return Response({self.source_field: ["This field is required."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            invoice = billing.make_draft(self.kind, source_id, user=request.user)
        except (ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)


class _MakeDraftsView(TenantScopedMixin, APIView):
    """Make a draft invoice for each ticked row of the Not invoiced tab."""
    kind = None
    permission_classes = [IsAuthenticated, IsTenantMember, IsFinanceOrOwnerOrHOD]

    def post(self, request):
        ids = request.data.get("ids")
        if not isinstance(ids, list) or not ids:
            return Response({"ids": ["Tick at least one row."]}, status=status.HTTP_400_BAD_REQUEST)
        made, skipped = billing.make_drafts(self.kind, ids, user=request.user)
        return Response({"made": len(made), "skipped": skipped}, status=status.HTTP_200_OK)


class _MarkSentView(TenantScopedMixin, APIView):
    """Mark the ticked draft invoices as sent (who may send one: Owner/HOD)."""
    kind = None
    permission_classes = [IsAuthenticated, IsTenantMember, IsOwnerOrHOD]

    def post(self, request):
        ids = request.data.get("invoice_ids")
        if not isinstance(ids, list) or not ids:
            return Response({"invoice_ids": ["Tick at least one draft."]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"sent": billing.mark_sent(self.kind, ids, user=request.user)})


class ClearanceMakeDraftsView(_MakeDraftsView):
    kind = "clearance"


class TransportMakeDraftsView(_MakeDraftsView):
    kind = "transport"


class ClearanceMarkSentView(_MarkSentView):
    kind = "clearance"


class TransportMarkSentView(_MarkSentView):
    kind = "transport"


class ClearanceBillingView(_BillingListView):
    kind = "clearance"

    @extend_schema(summary="Clearance Billing: files to invoice and clearance invoices by state",
                   parameters=_LIST_PARAMETERS, responses={200: dict})
    def get(self, request):
        return super().get(request)


class TransportBillingView(_BillingListView):
    kind = "transport"

    @extend_schema(summary="Transport Billing: trips to invoice and trip invoices by state",
                   parameters=_LIST_PARAMETERS, responses={200: dict})
    def get(self, request):
        return super().get(request)


class ClearanceMakeDraftView(_MakeDraftView):
    kind = "clearance"
    source_field = "clearance_file"

    @extend_schema(summary="Make a draft invoice for what a clearance file has not yet invoiced",
                   request={"application/json": {"type": "object", "properties": {"clearance_file": {"type": "string"}}}},
                   responses={201: InvoiceSerializer})
    def post(self, request):
        return super().post(request)


class TransportMakeDraftView(_MakeDraftView):
    kind = "transport"
    source_field = "trip"

    @extend_schema(summary="Make a draft invoice for what a trip has not yet invoiced",
                   request={"application/json": {"type": "object", "properties": {"trip": {"type": "string"}}}},
                   responses={201: InvoiceSerializer})
    def post(self, request):
        return super().post(request)
