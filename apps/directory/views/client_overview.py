from django.core.paginator import Paginator
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bond.serializers import InBondFileSerializer
from apps.clearance.serializers import ClearanceFileSerializer
from apps.directory.models import Client
from apps.directory.permissions import CanViewClient360
from apps.directory.serializers import ClientSerializer
from apps.directory.services.client_overview_service import (
    get_bond_files_queryset, get_bond_files_stats, get_clearance_status_breakdown,
    get_client_financial_summary,
)
from apps.finance.serializers import InvoiceSerializer
from apps.transportation.serializers import TripSerializer


def _paginate(queryset, request, prefix, default_page_size=20):
    """Independent pagination per sub-list, query params namespaced by
    `prefix` (e.g. `files_page`/`files_page_size`) -- matches Thosmamis's
    own `ClientOverviewView` convention exactly, since the client has
    several sub-lists on one response and a single shared `page` param
    would only ever paginate one of them."""
    try:
        page_number = int(request.query_params.get(f"{prefix}_page", 1))
    except (TypeError, ValueError):
        page_number = 1
    try:
        page_size = int(request.query_params.get(f"{prefix}_page_size", default_page_size))
    except (TypeError, ValueError):
        page_size = default_page_size
    page_size = max(1, min(page_size, 100))

    paginator = Paginator(queryset, page_size)
    page = paginator.get_page(page_number)
    meta = {
        "count": paginator.count,
        "page": page.number,
        "num_pages": paginator.num_pages,
        "has_next": page.has_next(),
        "has_previous": page.has_previous(),
    }
    return page.object_list, meta


class ClientOverviewView(APIView):
    """GET: Client 360 -- profile, clearance files, transportation trips,
    invoices (paginated, split outstanding vs. paid/cancelled), bond
    files, and a financial summary broken out by currency. Matches
    Thosmamis's `ClientOverviewView` (`apps/accounts/views/client_views.py`).
    Visible to Owner/Admin/HOD or Finance -- see `CanViewClient360`."""

    permission_classes = [IsAuthenticated, CanViewClient360]

    def get(self, request, pk=None):
        try:
            client = Client.internal.get(pk=pk)
        except Client.DoesNotExist:
            return Response({"detail": "Client not found."}, status=404)

        files_qs = client.clearance_files.exclude(status="deleted").select_related("file_type").order_by("-created_at")
        files_page, files_meta = _paginate(files_qs, request, "files")

        trips_qs = client.trips.exclude(status="deleted").order_by("-departure_date")
        trips_page, trips_meta = _paginate(trips_qs, request, "trips")

        invoices_base = client.invoices.filter(status="active")
        outstanding_qs = invoices_base.filter(invoice_status__in=["sent", "partially_paid", "overdue"]).order_by("-invoice_date")
        paid_or_cancelled_qs = invoices_base.filter(invoice_status__in=["paid", "cancelled"]).order_by("-invoice_date")
        outstanding_page, outstanding_meta = _paginate(outstanding_qs, request, "outstanding_invoices")
        paid_page, paid_meta = _paginate(paid_or_cancelled_qs, request, "paid_invoices")

        bond_files_qs = get_bond_files_queryset(client)
        bond_files_page, bond_files_meta = _paginate(bond_files_qs, request, "bond_files")

        return Response({
            "client": ClientSerializer(client, context={"request": request}).data,
            "financial_summary": get_client_financial_summary(client),
            "files": {
                "status_breakdown": get_clearance_status_breakdown(client),
                "pagination": files_meta,
                "results": ClearanceFileSerializer(files_page, many=True).data,
            },
            "trips": {
                "pagination": trips_meta,
                "results": TripSerializer(trips_page, many=True).data,
            },
            "invoices": {
                "outstanding": {
                    "pagination": outstanding_meta,
                    "results": InvoiceSerializer(outstanding_page, many=True).data,
                },
                "paid_or_cancelled": {
                    "pagination": paid_meta,
                    "results": InvoiceSerializer(paid_page, many=True).data,
                },
            },
            "bond_files": {
                "stats": get_bond_files_stats(client),
                "pagination": bond_files_meta,
                "results": InBondFileSerializer(bond_files_page, many=True).data,
            },
        })
