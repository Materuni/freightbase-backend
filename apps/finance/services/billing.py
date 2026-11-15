"""The Clearance Billing and Transport Billing pages: what is left to bill,
what clients owe, what is paid.

Tabs (the same on both pages)
  to_invoice  files / trips whose agreed amount is more than their invoices
              (any state) cover — "Make draft invoice" ("Not invoiced")
  no_financials  files / trips with nothing agreed yet: nothing to bill
  draft       invoices made but not sent — "Mark as sent"
  owed        sent and still owed: unpaid, part paid or overdue
  overdue     owed and past the due date
  paid        paid in full
  invoices    every invoice that counts

An invoice's state comes from its amounts and due date, never from the stored
invoice_status alone ("overdue" is not stored at all), so a tab, its count and
the money above it always describe the same invoices.

Filters: year (the file's / trip's own year; default this year; "all"),
client, currency, search (number, client, invoice number), from / to
(invoice date, invoice tabs only).

Amounts in different currencies are never added together.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.finance.models import Invoice, InvoiceLineItem

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MONEY = DecimalField(max_digits=14, decimal_places=2)

KINDS = ("clearance", "transport")
SOURCE_TAB = "to_invoice"
NO_FINANCIALS_TAB = "no_financials"
SOURCE_TABS = (SOURCE_TAB, NO_FINANCIALS_TAB)
INVOICE_TABS = ("draft", "owed", "overdue", "paid", "invoices")
TABS = SOURCE_TABS + INVOICE_TABS
# ?status= on the Invoices tab (Thosmamis' status filter).
INVOICE_STATUSES = ("draft", "unpaid", "part_paid", "overdue", "paid", "owed")

OWED = F("total_amount") - F("paid_amount")


# ── invoices ────────────────────────────────────────────────────────────

def live_invoices(queryset=None):
    """Invoices that count: not deleted, not cancelled."""
    queryset = Invoice.internal.all() if queryset is None else queryset
    return queryset.exclude(invoice_status="cancelled")


def in_state(queryset, state):
    """Narrow invoices to one tab. "invoices" (or anything else) keeps all."""
    today = timezone.localdate()
    issued = queryset.exclude(invoice_status="draft")
    if state == "draft":
        queryset = queryset.filter(invoice_status="draft")
    elif state == "owed":
        queryset = issued.filter(total_amount__gt=F("paid_amount"))
    elif state == "overdue":
        queryset = issued.filter(total_amount__gt=F("paid_amount"), due_date__lt=today)
    elif state == "paid":
        queryset = issued.filter(total_amount__gt=0, paid_amount__gte=F("total_amount"))
    return queryset.order_by("-invoice_date", "-created_at")


def with_status(queryset, status):
    """The Invoices tab's status filter: one payment state, or every owed one."""
    issued = queryset.exclude(invoice_status="draft")
    if status == "unpaid":
        return issued.filter(total_amount__gt=0, paid_amount__lte=0)
    if status == "part_paid":
        return issued.filter(paid_amount__gt=0, total_amount__gt=F("paid_amount"))
    if status in ("draft", "overdue", "paid", "owed"):
        return in_state(queryset, status)
    return queryset


def invoice_state(invoice, today=None):
    """One word for an invoice row: draft, paid, overdue, part_paid or unpaid."""
    today = today or timezone.localdate()
    if invoice.invoice_status == "cancelled":
        return "cancelled"
    if invoice.invoice_status == "draft":
        return "draft"
    if invoice.total_amount > 0 and invoice.paid_amount >= invoice.total_amount:
        return "paid"
    if invoice.due_date and invoice.due_date < today:
        return "overdue"
    return "part_paid" if invoice.paid_amount > 0 else "unpaid"


def _per_currency(queryset, expression):
    return {
        row["currency"]: row["t"] or ZERO
        for row in queryset.order_by().values("currency").annotate(t=Sum(expression))
    }


def ageing(queryset):
    """Money owed on sent invoices by days past due, per currency."""
    today = timezone.localdate()
    out = {}
    rows = in_state(queryset, "owed").values_list("currency", "due_date", "total_amount", "paid_amount")
    for currency, due, total, paid in rows:
        buckets = out.setdefault(
            currency, {"no_due_date": ZERO, "current": ZERO, "d1_30": ZERO, "d31_60": ZERO, "d60_plus": ZERO},
        )
        owed = total - paid
        if due is None:
            buckets["no_due_date"] += owed
            continue
        late = (today - due).days
        key = "current" if late <= 0 else "d1_30" if late <= 30 else "d31_60" if late <= 60 else "d60_plus"
        buckets[key] += owed
    return out


# ── what is being billed: clearance files or trips ──────────────────────

def _year(params):
    raw = (params.get("year") or "").strip()
    if raw == "all":
        return None
    return int(raw) if raw.isdigit() else timezone.localdate().year


def _invoiced_subquery(fk, currency_field):
    """What a file's / trip's invoices already cover, in its own currency."""
    rows = (
        live_invoices().filter(**{fk: OuterRef("pk")}, currency=OuterRef(currency_field))
        .order_by().values(fk).annotate(t=Sum("total_amount")).values("t")[:1]
    )
    return Coalesce(Subquery(rows, output_field=MONEY), Value(ZERO), output_field=MONEY)


def _files(params):
    from apps.clearance.models import ClearanceFile

    qs = ClearanceFile.internal.exclude(file_status="Delete").select_related("client")
    year = _year(params)
    if year:
        qs = qs.filter(file_year=year)
    if params.get("client"):
        qs = qs.filter(client_id=params["client"])
    if params.get("currency"):
        qs = qs.filter(currency=str(params["currency"]).upper())
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(file_ref__icontains=search) | Q(client__name__icontains=search)
                       | Q(bl_number__icontains=search))
    return qs.annotate(
        _agreed=F("quotation_agreed") + F("agency_fee") + F("debt_note"),
        _invoiced=_invoiced_subquery("clearance_file", "currency"),
    )


def _trips(params):
    from apps.transportation.models import Trip, TripAdditionalCharge

    qs = Trip.internal.exclude(trip_status="cancelled").select_related("client")
    year = _year(params)
    if year:
        qs = qs.filter(trip_year=year)
    if params.get("client"):
        qs = qs.filter(client_id=params["client"])
    if params.get("currency"):
        qs = qs.filter(currency=str(params["currency"]).upper())
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(reference__icontains=search) | Q(client__name__icontains=search)
                       | Q(destination__icontains=search))
    charges = (
        TripAdditionalCharge.objects.filter(trip=OuterRef("pk"), currency=OuterRef("currency"))
        .order_by().values("trip").annotate(t=Sum("amount")).values("t")[:1]
    )
    # The same "total billable" the trip's own finance tab shows.
    return qs.annotate(
        _agreed=F("quotation_amount") + Coalesce(Subquery(charges, output_field=MONEY), Value(ZERO), output_field=MONEY),
        _invoiced=_invoiced_subquery("trip", "currency"),
    )


_SOURCES = {
    "clearance": {"scope": _files, "fk": "clearance_file", "order": ("-file_year", "-file_number")},
    "transport": {"scope": _trips, "fk": "trip", "order": ("-trip_year", "-trip_number")},
}


def _to_invoice(kind, params):
    source = _SOURCES[kind]
    return source["scope"](params).filter(_agreed__gt=F("_invoiced") + CENT).order_by(*source["order"])


def _invoices(kind, params):
    """Invoices of the files / trips in scope; search also finds an invoice number."""
    source = _SOURCES[kind]
    fk = source["fk"]
    unsearched = {k: v for k, v in params.items() if k != "search"}
    qs = live_invoices().filter(**{f"{fk}__in": source["scope"](unsearched).values("pk")})
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(**{f"{fk}__in": source["scope"](params).values("pk")})
                       | Q(invoice_number__icontains=search))
    start, end = parse_date(params.get("from") or ""), parse_date(params.get("to") or "")
    if start:
        qs = qs.filter(invoice_date__gte=start)
    if end:
        qs = qs.filter(invoice_date__lte=end)
    return qs.select_related("client", "clearance_file", "trip")


def _no_financials(kind, params):
    source = _SOURCES[kind]
    return source["scope"](params).filter(_agreed__lte=0).order_by(*source["order"])


def queryset(kind, tab, params):
    if tab == SOURCE_TAB:
        return _to_invoice(kind, params)
    if tab == NO_FINANCIALS_TAB:
        return _no_financials(kind, params)
    qs = in_state(_invoices(kind, params), tab)
    if tab == "invoices" and params.get("status") in INVOICE_STATUSES:
        qs = with_status(qs, params["status"]).order_by("-invoice_date", "-created_at")
    return qs


def counts(kind, params):
    unfiltered = {k: v for k, v in params.items() if k != "status"}
    out = {tab: queryset(kind, tab, unfiltered).count() for tab in TABS}
    try:  # the Payments tab: receipts on this page's invoices (or not yet on any)
        from apps.finance.services import receipts
        out["payments"] = receipts.receipt_queryset({
            "source": kind, **{k: params[k] for k in ("client", "currency", "search") if params.get(k)},
        }).count()
    except Exception:  # noqa: BLE001 -- a count must never break the page
        pass
    return out


def summary(kind, params):
    """Per currency: still to invoice, owed, overdue, and the owed money by age."""
    invoices = _invoices(kind, params)
    to_invoice = {}
    for row in _to_invoice(kind, params).values("currency", "_agreed", "_invoiced"):
        to_invoice[row["currency"]] = to_invoice.get(row["currency"], ZERO) + (row["_agreed"] - row["_invoiced"])
    owed = _per_currency(in_state(invoices, "owed"), OWED)
    overdue = _per_currency(in_state(invoices, "overdue"), OWED)
    ages = ageing(invoices)
    return [
        {
            "currency": currency,
            "to_invoice": str(to_invoice.get(currency, ZERO)),
            "owed": str(owed.get(currency, ZERO)),
            "overdue": str(overdue.get(currency, ZERO)),
            "ageing": {k: str(v) for k, v in ages.get(currency, {}).items()},
        }
        for currency in sorted(set(to_invoice) | set(owed))
    ]


# ── rows ────────────────────────────────────────────────────────────────

def _source_row(kind, obj):
    remaining = max(obj._agreed - obj._invoiced, ZERO)
    return {
        "kind": "file" if kind == "clearance" else "trip",
        "id": str(obj.id),
        "ref": obj.file_ref if kind == "clearance" else obj.reference,
        "client": str(obj.client_id),
        "client_name": obj.client.name if obj.client_id else None,
        "currency": obj.currency,
        "agreed": str(obj._agreed),
        "invoiced": str(obj._invoiced),
        "not_invoiced": str(remaining),
        # Where the work stands, for the No financials tab.
        "stage": obj.get_file_status_display() if kind == "clearance" else obj.get_trip_status_display(),
    }


def _invoice_row(kind, invoice, today):
    source = invoice.clearance_file if kind == "clearance" else invoice.trip
    state = invoice_state(invoice, today)
    return {
        "kind": "invoice",
        "id": str(invoice.id),
        "invoice_number": invoice.invoice_number,
        "source_id": str(source.id) if source else None,
        "ref": (source.file_ref if kind == "clearance" else source.reference) if source else None,
        "client": str(invoice.client_id),
        "client_name": invoice.client.name if invoice.client_id else None,
        "currency": invoice.currency,
        "invoice_date": invoice.invoice_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "total_amount": str(invoice.total_amount),
        "paid_amount": str(invoice.paid_amount),
        "outstanding_amount": str(invoice.outstanding_amount),
        "state": state,
        "days_overdue": (today - invoice.due_date).days if state == "overdue" else 0,
    }


def serialize_page(kind, tab, items):
    if tab in SOURCE_TABS:
        return [_source_row(kind, obj) for obj in items]
    today = timezone.localdate()
    return [_invoice_row(kind, invoice, today) for invoice in items]


# ── make a draft invoice for what is not yet invoiced ───────────────────

def make_draft(kind, source_id, user=None):
    """Draft invoice for the part of a file / trip not yet on an invoice.

    The first invoice lists what was agreed part by part; a later one (the
    agreement grew after invoicing) is one line for the balance. The row is
    locked first, so two people pressing the button together make one draft
    between them, not two.
    """
    if kind not in KINDS:
        raise ValueError("Unknown billing page.")
    source = _SOURCES[kind]
    with transaction.atomic():
        model = source["scope"]({"year": "all"}).model
        if not model.internal.select_for_update().filter(pk=source_id).exists():
            raise ValueError("That file or trip was not found.")
        obj = source["scope"]({"year": "all"}).filter(pk=source_id).first()
        if obj is None:
            raise ValueError("That file or trip cannot be invoiced (it is cancelled or deleted).")
        remaining = obj._agreed - obj._invoiced
        if remaining < CENT:
            raise ValueError("Everything agreed is already on an invoice.")
        ref = obj.file_ref if kind == "clearance" else obj.reference
        invoice = Invoice.objects.create(
            client=obj.client, invoice_type=kind, invoice_date=timezone.localdate(), currency=obj.currency,
            **{source["fk"]: obj},
        )
        for order, (description, amount) in enumerate(_draft_lines(kind, obj, ref, remaining), start=1):
            InvoiceLineItem.objects.create(
                invoice=invoice, description=description, quantity=1, unit_price=amount, line_order=order,
            )
        invoice.refresh_from_db()
        return invoice


def make_drafts(kind, source_ids, user=None):
    """Ticked rows of the Not invoiced tab: one draft each. Returns how many
    were made and why the others were skipped."""
    made, skipped = [], []
    for source_id in source_ids or []:
        try:
            made.append(make_draft(kind, source_id, user=user))
        except (ValueError, TypeError) as exc:
            skipped.append({"id": str(source_id), "detail": str(exc)})
    return made, skipped


def mark_sent(kind, invoice_ids, user=None):
    """Ticked drafts of the Invoices tab: mark them sent. Only drafts of this
    page's kind; anything else is left alone. Returns how many were sent."""
    fk = _SOURCES[kind]["fk"]
    sent = 0
    with transaction.atomic():
        drafts = (live_invoices().select_for_update()
                  .filter(pk__in=list(invoice_ids or []), invoice_status="draft", **{f"{fk}__isnull": False}))
        for invoice in drafts:
            invoice.mark_as_sent(user=user)
            sent += 1
    return sent


def _draft_lines(kind, obj, ref, remaining):
    if obj._invoiced > 0:
        return [(f"Balance not yet invoiced — {ref}", remaining)]
    if kind == "clearance":
        parts = [("Agreed quotation", obj.quotation_agreed), ("Agency fee", obj.agency_fee),
                 ("Debt note", obj.debt_note)]
        return [(f"{label} — file {ref}", amount) for label, amount in parts if amount and amount > 0]
    route = " → ".join(part for part in (obj.origin, obj.destination) if part)
    return [(f"Transport — trip {ref}" + (f" ({route})" if route else ""), remaining)]


def open_draft(kind, source_id):
    """The one draft kept in step with a file / trip: not sent, nothing paid."""
    fk = _SOURCES[kind]["fk"]
    return (live_invoices().filter(**{fk: source_id}, invoice_status="draft", paid_amount=0, sent_date__isnull=True)
            .order_by("-created_at").first())


def sync_draft(kind, source_id, user=None):
    """Keep one draft invoice in step with what is agreed (Thosmamis
    sync_draft_invoice), so nobody has to make invoices by hand.

    Whatever is agreed beyond invoices already sent or paid sits in one draft.
    Saving the financials (or the trip's quotation) again rewrites that draft;
    once it is sent -- or a payment is recorded on it -- it is fixed, and a later
    increase opens a new draft for the difference only. If nothing is left to
    bill, an untouched draft is cancelled. Returns the draft or None.
    """
    if kind not in KINDS:
        raise ValueError("Unknown billing page.")
    source = _SOURCES[kind]
    fk = source["fk"]
    with transaction.atomic():
        model = source["scope"]({"year": "all"}).model
        if not model.internal.select_for_update().filter(pk=source_id).exists():
            return None
        obj = source["scope"]({"year": "all"}).filter(pk=source_id).first()
        draft = open_draft(kind, source_id)
        if obj is None:  # cancelled or deleted
            if draft:
                draft.cancel(user, "Not needed: the file or trip was cancelled.")
            return None

        others = live_invoices().filter(**{fk: source_id}, currency=obj.currency)
        if draft is not None:
            others = others.exclude(pk=draft.pk)
        billed = others.aggregate(t=Sum("total_amount"))["t"] or ZERO
        remaining = (obj._agreed or ZERO) - billed
        if remaining < CENT:
            if draft:
                draft.cancel(user, "Not needed: nothing is left to bill.")
            return None

        ref = obj.file_ref if kind == "clearance" else obj.reference
        if draft is None:
            draft = Invoice.objects.create(
                client=obj.client, invoice_type=kind, invoice_date=timezone.localdate(), currency=obj.currency,
                notes="Made automatically from the " + ("file's financial details." if kind == "clearance" else "trip's quotation."),
                **{fk: obj},
            )
        else:
            changed = []
            if draft.currency != obj.currency:
                draft.currency, changed = obj.currency, changed + ["currency"]
            if draft.client_id != obj.client_id:
                draft.client, changed = obj.client, changed + ["client"]
            if changed:
                draft.save(update_fields=changed + ["updated_at"])
            for line in draft.line_items.all():
                line.void(changed_by=user)
        obj._invoiced = billed  # a later draft is one "balance" line
        for order, (description, amount) in enumerate(_draft_lines(kind, obj, ref, remaining), start=1):
            InvoiceLineItem.objects.create(
                invoice=draft, description=description, quantity=1, unit_price=amount, line_order=order,
            )
        draft.refresh_from_db()
        return draft


def sync_draft_quietly(kind, source_id, user=None):
    """For save hooks: billing must never stop the financials or trip saving."""
    import logging
    try:
        return sync_draft(kind, source_id, user=user)
    except Exception:  # noqa: BLE001 -- logged, and the page can still make a draft by hand
        logging.getLogger(__name__).exception("Could not sync the draft invoice for %s %s", kind, source_id)
        return None
