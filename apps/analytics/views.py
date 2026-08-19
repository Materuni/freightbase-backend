from datetime import date, timedelta
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import IsTenantMember
from apps.directory.models import Client
from apps.fleet.models import Vehicle
from apps.transportation.models import Trip
from apps.clearance.models import ClearanceFile
from apps.finance.models import Invoice
from apps.fuel.models import FuelOrder
from apps.bond.models import InBondFile
from apps.cash.models import CashRequest, ContainerDeposit
from apps.letters.models import Letter
from apps.analytics.models import ReportJob
from apps.analytics.registry import REPORT_TYPES
from apps.analytics.serializers import ReportJobSerializer
from apps.analytics.services import run_report


def _breakdown(qs, field):
    rows = qs.values(field).annotate(n=Count("id")).order_by("-n")
    return [{"label": r[field] or "unknown", "value": r["n"]} for r in rows]


def _f(x):
    return float(x or 0)


class AnalyticsView(APIView):
    """Aggregated analytics for the current tenant's workspace."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        invoices = Invoice.objects.all()
        trips = Trip.objects.all()
        fuel = FuelOrder.objects.all()

        total_billed = invoices.aggregate(s=Sum("total_amount"))["s"] or 0
        total_paid = invoices.aggregate(s=Sum("paid_amount"))["s"] or 0

        since = (date.today().replace(day=1) - timedelta(days=180)).replace(day=1)
        rev_rows = (invoices.filter(invoice_date__gte=since)
                    .annotate(m=TruncMonth("invoice_date")).values("m")
                    .annotate(billed=Sum("total_amount"), paid=Sum("paid_amount")).order_by("m"))
        monthly_revenue = [{"month": r["m"].strftime("%b"), "billed": _f(r["billed"]), "paid": _f(r["paid"])} for r in rev_rows]

        trip_rows = (trips.exclude(departure_date=None).filter(departure_date__gte=since)
                     .annotate(m=TruncMonth("departure_date")).values("m")
                     .annotate(n=Count("id")).order_by("m"))
        monthly_trips = [{"month": r["m"].strftime("%b"), "count": r["n"]} for r in trip_rows]

        top = invoices.values("client__name").annotate(billed=Sum("total_amount")).order_by("-billed")[:6]
        top_clients = [{"name": r["client__name"], "billed": _f(r["billed"])} for r in top]

        recent = invoices.order_by("-invoice_date", "-created_at")[:6]
        recent_invoices = [{
            "invoice_number": i.invoice_number, "client": getattr(i.client, "name", "—"),
            "total_amount": _f(i.total_amount), "invoice_status": i.invoice_status,
            "invoice_date": i.invoice_date.isoformat() if i.invoice_date else None,
        } for i in recent.select_related("client")]

        bond_files = InBondFile.objects.all()
        chassis_totals = bond_files.aggregate(
            units=Sum("number_of_units"), released=Sum("released_count"), exited=Sum("exited_count"))
        cash_requests = CashRequest.objects.all()
        deposits = ContainerDeposit.objects.all()
        letters = Letter.objects.all()

        return Response({
            "kpis": {
                "clients": Client.objects.count(),
                "vehicles": Vehicle.objects.count(),
                "trips": trips.count(),
                "active_trips": trips.filter(trip_status="in_transit").count(),
                "clearance_files": ClearanceFile.objects.count(),
                "invoices": invoices.count(),
                "fuel_orders": fuel.count(),
                "total_billed": _f(total_billed),
                "total_paid": _f(total_paid),
                "outstanding": _f(total_billed) - _f(total_paid),
                "fuel_liters": _f(fuel.aggregate(s=Sum("liters_issued"))["s"]),
                "fuel_cost": _f(fuel.aggregate(s=Sum("total_cost"))["s"]),
                "fleet_available": Vehicle.objects.filter(operational_status="available").count(),
                "bond_files": bond_files.count(),
                "bond_files_open": bond_files.filter(close_status="pending").count(),
                "chassis_units": chassis_totals["units"] or 0,
                "chassis_released": chassis_totals["released"] or 0,
                "chassis_exited": chassis_totals["exited"] or 0,
                "cash_requests_pending": cash_requests.filter(approval_status="pending").count(),
                "cash_requests_unpaid": cash_requests.filter(
                    approval_status="approved", payment_status__in=["not_paid", "partially_paid"],
                ).count(),
                "cash_amount_approved": _f(cash_requests.aggregate(s=Sum("amount_approved"))["s"]),
                "cash_amount_paid": _f(cash_requests.aggregate(s=Sum("amount_paid"))["s"]),
                "container_deposits_held": _f(deposits.exclude(deposit_status="refunded").aggregate(s=Sum("amount"))["s"]),
                "letters_pending": letters.filter(approval_status="pending").count(),
                "letters_sent": letters.filter(approval_status="sent").count(),
            },
            "trip_status": _breakdown(trips, "trip_status"),
            "clearance_status": _breakdown(ClearanceFile.objects.all(), "file_status"),
            "invoice_status": _breakdown(invoices, "invoice_status"),
            "fleet_status": _breakdown(Vehicle.objects.all(), "operational_status"),
            "bond_close_status": _breakdown(bond_files, "close_status"),
            "cash_approval_status": _breakdown(cash_requests, "approval_status"),
            "deposit_status": _breakdown(deposits, "deposit_status"),
            "letter_status": _breakdown(letters, "approval_status"),
            "client_service_type": _breakdown(Client.objects.all(), "service_type"),
            "fuel_order_status": _breakdown(fuel, "order_status"),
            "monthly_revenue": monthly_revenue,
            "monthly_trips": monthly_trips,
            "top_clients": top_clients,
            "recent_invoices": recent_invoices,
        })


class ReportTypesView(APIView):
    """What the 'New report' picker in the UI lists — static, but served
    from the same registry the generator reads, so they can never drift."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        return Response([
            {"id": rid, "name": name, **meta}
            for rid, (name, _builder, meta) in REPORT_TYPES.items()
        ])


class ReportJobViewSet(viewsets.ModelViewSet):
    """Shared-schema model (like billing.Subscription) — every queryset is
    explicitly scoped to request.tenant since there's no schema boundary
    doing it automatically here."""
    serializer_class = ReportJobSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    http_method_names = ["get", "post", "head", "options"]  # no edit/delete — a job is a record, not a resource

    def get_queryset(self):
        return ReportJob.objects.filter(tenant=self.request.tenant).select_related("requested_by")

    def perform_create(self, serializer):
        job = serializer.save(tenant=self.request.tenant, requested_by=self.request.user)
        run_report(job)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        from django.http import FileResponse
        job = self.get_object()
        if not job.file:
            return Response({"detail": "This report has no file yet."}, status=404)
        return FileResponse(job.file.open("rb"), as_attachment=True, filename=job.file.name.rsplit("/", 1)[-1])
