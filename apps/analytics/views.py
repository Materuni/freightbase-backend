from datetime import date, timedelta
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import IsTenantMember
from apps.directory.models import Client
from apps.fleet.models import Vehicle
from apps.operations.models import ClearanceFile, Trip
from apps.finance.models import Invoice
from apps.fuel.models import FuelOrder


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
            },
            "trip_status": _breakdown(trips, "trip_status"),
            "clearance_status": _breakdown(ClearanceFile.objects.all(), "file_status"),
            "invoice_status": _breakdown(invoices, "invoice_status"),
            "fleet_status": _breakdown(Vehicle.objects.all(), "operational_status"),
            "monthly_revenue": monthly_revenue,
            "monthly_trips": monthly_trips,
            "top_clients": top_clients,
            "recent_invoices": recent_invoices,
        })
