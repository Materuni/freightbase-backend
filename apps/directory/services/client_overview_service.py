"""Aggregation service for the Client 360 view. Financial summary is
broken out by currency throughout -- never summed across currencies,
matching Thosmamis's own explicit rule (its `get_combined_revenue()`
docstring says to prefer the currency-broken-out version instead; that
discipline is followed here from the start, no combined-revenue helper
built at all). Ported from Thosmamis's
`apps.accounts.services.client_overview_service` (read in full against
thosmamis_backend), adapted to Freightbase's actual field/related names
-- see rules.md for the specific differences."""
from decimal import Decimal

from django.db.models import Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce


def get_clearance_financial_summary(client):
    """Total clearance billing (quotation_agreed + agency_fee + debt_note)
    by currency. No "collected" figure -- clearance files don't track
    client payments the same way transportation invoices do."""
    rows = client.clearance_files.exclude(status="deleted").values("currency").annotate(
        billed_total=Coalesce(Sum(F("quotation_agreed") + F("agency_fee") + F("debt_note")), Value(Decimal("0.00"))),
        file_count=Count("id"),
    )
    return {row["currency"]: {"billed_total": row["billed_total"], "file_count": row["file_count"]} for row in rows}


def get_transportation_financial_summary(client):
    """Invoiced / collected / outstanding totals by currency for this
    client's invoices. Excludes cancelled and soft-deleted invoices -- a
    cancelled invoice was never real revenue. Includes both clearance-
    and transport-type invoices (Freightbase's Invoice has no
    client-side distinction between the two beyond `invoice_type`) --
    named to match Thosmamis's key, but see rules.md for why it isn't
    filtered to `invoice_type='transport'` only."""
    rows = client.invoices.filter(status="active").exclude(invoice_status="cancelled").values("currency").annotate(
        invoiced_total=Coalesce(Sum("total_amount"), Value(Decimal("0.00"))),
        collected_total=Coalesce(Sum("paid_amount"), Value(Decimal("0.00"))),
        outstanding_total=Coalesce(Sum(F("total_amount") - F("paid_amount")), Value(Decimal("0.00"))),
        invoice_count=Count("id"),
    )
    return {
        row["currency"]: {
            "invoiced_total": row["invoiced_total"],
            "collected_total": row["collected_total"],
            "outstanding_total": row["outstanding_total"],
            "invoice_count": row["invoice_count"],
        }
        for row in rows
    }


def get_client_financial_summary(client):
    """{'clearance': {<currency>: {...}}, 'transportation': {<currency>: {...}}}"""
    return {
        "clearance": get_clearance_financial_summary(client),
        "transportation": get_transportation_financial_summary(client),
    }


def get_clearance_status_breakdown(client):
    """Count of (non-deleted) clearance files per business status, for the
    files sub-list header. Grouped by `file_status` (opened/assigned/
    submitted/pending/under_finance/closed), not the generic `status`
    soft-delete field -- `file_status` is what Thosmamis's own status
    breakdown actually represents (a stage in the clearance workflow),
    matching this program's established StatusModel-vs-business-status
    field split."""
    rows = client.clearance_files.exclude(status="deleted").values("file_status").annotate(count=Count("id"))
    return {row["file_status"]: row["count"] for row in rows}


def get_bond_files_queryset(client):
    """Bond files for this client. Freightbase's `InBondFile.client` FK is
    required (not nullable) -- unlike Thosmamis's `InBondDetails`, which
    reaches a client either directly or via its linked clearance file
    (`Q(client=client) | Q(clearance_file__client=client)`), Freightbase's
    model has no `clearance_file` FK at all (it links to `trip` instead),
    so every bond file is already, always, directly tied to one client. A
    plain reverse-FK query is the complete, correct set -- no OR needed.
    See rules.md."""
    return client.bond_files.exclude(status="deleted").select_related("trip").order_by("-created_at")


def get_bond_files_stats(client):
    """Bond file counts + chassis totals for this client, for the bond
    files sub-list header. Freightbase's `InBondFile` keeps cached
    `chassis_count`/`released_count`/`exited_count` (recomputed on every
    `ChassisUnit` change, Module 7), not Thosmamis's
    `remaining_chassis_count`/`remaining_chassis_on_exit_status_count`/
    `exited_chasis_count` field names -- summed here under names that
    match what Freightbase actually has, not Thosmamis's."""
    rows = get_bond_files_queryset(client).aggregate(
        total=Count("id"),
        closed=Count("id", filter=Q(close_status="closed")),
        pending=Count("id", filter=Q(close_status="pending")),
        chassis_total=Coalesce(Sum("chassis_count"), Value(0)),
        released_total=Coalesce(Sum("released_count"), Value(0)),
        exited_total=Coalesce(Sum("exited_count"), Value(0)),
    )
    return rows
