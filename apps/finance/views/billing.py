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
    OpenApiParameter("tab", str, description="to_invoice (default) | draft | owed | overdue | paid | invoices"),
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
