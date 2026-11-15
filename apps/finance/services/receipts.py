"""Client receipts: record money once, split it across the client's invoices.

Rules
- One receipt, one client, one currency. Splits go to that client's open
  invoices in the same currency — clearance files, trips, or both.
- Each split is at most the invoice's outstanding; all splits together are at
  most the receipt. What is left is the client's credit, applied later with
  apply_credit (oldest receipt first).
- A split onto a trip's invoice also records a confirmed TripPayment, so the
  trip's own finance tab sees the money; cancelling the receipt cancels it.
- Cancelling a receipt (with a reason) cancels its splits; the invoices fall
  back to unpaid / part paid. Nothing here touches branch cash balances.
- The same attempt sent twice (same one-time key) records once.
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Exists, F, OuterRef, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.finance.models import ClientReceipt, Invoice, Payment

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
SOURCES = ("clearance", "transport")
_SOURCE_FK = {"clearance": "clearance_file", "transport": "trip"}
_METHODS = {code for code, _ in Payment.METHOD}
_CURRENCIES = {code for code, _ in ClientReceipt.CURRENCY}


def _amount(value, what="Amount"):
    try:
        amount = Decimal(str(value).replace(",", "")).quantize(CENT)
    except (InvalidOperation, ValueError):
        raise ValueError(f'{what}: "{value}" is not an amount.')
    if amount < 0:
        raise ValueError(f"{what} cannot be negative.")
    return amount


def open_invoices(client, currency, source=None):
    """The client's invoices still owing in one currency, oldest first."""
    qs = (
        Invoice.internal.filter(client=client, currency=currency, total_amount__gt=F("paid_amount"))
        .exclude(invoice_status="cancelled")
    )
    if source in _SOURCE_FK:
        qs = qs.filter(**{f"{_SOURCE_FK[source]}__isnull": False})
    return qs.select_related("clearance_file", "trip").order_by("invoice_date", "created_at")


def credit(client, currency):
    """Money received from the client and not yet split onto invoices."""
    receipts = ClientReceipt.internal.filter(client=client, currency=currency, cancelled_at__isnull=True)
    return sum((receipt.unallocated() for receipt in receipts), ZERO)


def receipt_queryset(params):
    """Receipts for the Payments tab. ?source=clearance|transport (money on
    that kind of invoice, or not yet on any), client, currency, status (active
    default | cancelled | all), from / to (receipt date), search (receipt
    number, client, bank reference), credit=true (only those with credit
    left). Latest first."""
    allocated = Coalesce(
        Sum("allocations__amount", filter=Q(allocations__status="active")), Value(ZERO),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    qs = ClientReceipt.internal.select_related("client", "recorded_by").annotate(_allocated=allocated)
    source = params.get("source")
    if source in _SOURCE_FK:
        active = Payment.objects.filter(receipt=OuterRef("pk"))
        on_source = active.filter(**{f"invoice__{_SOURCE_FK[source]}__isnull": False})
        qs = qs.filter(Exists(on_source) | ~Exists(active))
    if params.get("client"):
        qs = qs.filter(client_id=params["client"])
    if params.get("currency"):
        qs = qs.filter(currency=str(params["currency"]).upper())
    status = params.get("status")
    if status == "cancelled":
        qs = qs.filter(cancelled_at__isnull=False)
    elif status != "all":
        qs = qs.filter(cancelled_at__isnull=True)
    start, end = parse_date(params.get("from") or ""), parse_date(params.get("to") or "")
    if start:
        qs = qs.filter(receipt_date__gte=start)
    if end:
        qs = qs.filter(receipt_date__lte=end)
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(receipt_number__icontains=search) | Q(client__name__icontains=search)
                       | Q(reference__icontains=search))
    if params.get("method") in _METHODS:
        qs = qs.filter(payment_method=params["method"])
    if str(params.get("credit") or "").lower() in ("1", "true"):
        qs = qs.filter(cancelled_at__isnull=True, amount__gt=F("_allocated"))
    return qs.order_by("-receipt_date", "-created_at")


def credit_summary(params):
    """Unused client credit behind the Payments tab: per client and currency
    (never added across currencies), largest first."""
    rows = {}
    scoped = {k: v for k, v in params.items() if k in ("source", "client", "currency", "search")}
    for receipt in receipt_queryset({**scoped, "credit": "true"}):
        key = (str(receipt.client_id), receipt.currency)
        left = receipt.amount - receipt._allocated
        entry = rows.setdefault(key, {"client": key[0], "client_name": receipt.client.name if receipt.client_id else None,
                                      "currency": receipt.currency, "credit": ZERO})
        entry["credit"] += left
    out = sorted(rows.values(), key=lambda r: r["credit"], reverse=True)
    return [{**r, "credit": str(r["credit"])} for r in out]


def _clean_splits(client, currency, allocations):
    """[(invoice, amount)], each invoice locked and the amount checked against
    what it still owes. Must run inside a transaction."""
    wanted = {}
    for row in allocations or []:
        amount = _amount(row.get("amount"), "Split")
        if amount == 0:
            continue
        invoice_id = str(row.get("invoice") or "")
        wanted[invoice_id] = wanted.get(invoice_id, ZERO) + amount
    if not wanted:
        return []
    try:
        allowed = {str(pk) for pk in open_invoices(client, currency).filter(pk__in=wanted).values_list("pk", flat=True)}
        locked = {str(i.pk): i for i in Invoice.internal.select_for_update().filter(pk__in=wanted)}
    except (ValueError, TypeError, ValidationError):  # a malformed id
        raise ValueError("A chosen invoice is not an open invoice of this client in this currency.")
    out = []
    for invoice_id, amount in wanted.items():
        invoice = locked.get(invoice_id)
        if invoice is None or invoice_id not in allowed:
            raise ValueError("A chosen invoice is not an open invoice of this client in this currency.")
        if amount > invoice.outstanding_amount:
            raise ValueError(f"{invoice.invoice_number}: only {invoice.outstanding_amount:,.2f} is outstanding.")
        out.append((invoice, amount))
    return out


def _pay(receipt, invoice, amount, user):
    """One split: a Payment on the invoice (and the trip-side record)."""
    trip_payment = None
    if invoice.trip_id:
        from apps.transportation.models import TripPayment

        trip_payment = TripPayment.objects.create(
            trip_id=invoice.trip_id,
            payment_type="final" if amount >= invoice.outstanding_amount else "partial",
            amount=amount, currency=receipt.currency, payment_status="confirmed",
            payment_date=receipt.receipt_date, received_date=receipt.receipt_date,
            payment_method=receipt.payment_method,
            reference_number=receipt.reference or receipt.receipt_number,
            notes=f"Receipt {receipt.receipt_number}", confirmed_by=user, confirmed_at=timezone.now(),
        )
    Payment.objects.create(
        invoice=invoice, receipt=receipt, trip_payment=trip_payment, amount=amount,
        payment_date=receipt.receipt_date, method=receipt.payment_method, reference=receipt.reference,
        notes=f"Receipt {receipt.receipt_number}", recorded_by=user,
    )
    invoice.update_status_from_payments()


def record_receipt(user, data, idempotency_key=None):
    """Record money received and split it. Returns (receipt, replayed)."""
    from apps.directory.models import Client

    idempotency_key = (idempotency_key or "").strip()[:64] or None
    if idempotency_key:
        earlier = ClientReceipt.internal.filter(idempotency_key=idempotency_key).first()
        if earlier:
            return earlier, True
    try:
        client = Client.internal.filter(pk=data.get("client")).first()
    except (ValueError, TypeError, ValidationError):  # a malformed id
        client = None
    if client is None:
        raise ValueError("Choose the client.")
    currency = str(data.get("currency") or "").upper()
    if currency not in _CURRENCIES:
        raise ValueError("Choose the currency.")
    amount = _amount(data.get("amount"))
    if amount <= 0:
        raise ValueError("Enter the amount received.")
    method = str(data.get("payment_method") or "bank")
    if method not in _METHODS:
        raise ValueError("Choose how the money was paid.")
    when = data.get("receipt_date")
    when = parse_date(when) if isinstance(when, str) else when
    when = when or timezone.localdate()

    try:
        with transaction.atomic():
            splits = _clean_splits(client, currency, data.get("allocations"))
            if sum((a for _, a in splits), ZERO) > amount:
                raise ValueError("The splits add up to more than the amount received.")
            receipt = ClientReceipt.objects.create(
                client=client, currency=currency, amount=amount, receipt_date=when, payment_method=method,
                reference=str(data.get("reference") or "").strip()[:100],
                notes=str(data.get("notes") or "").strip(),
                recorded_by=user, idempotency_key=idempotency_key,
            )
            for invoice, split in splits:
                _pay(receipt, invoice, split, user)
    except IntegrityError:
        # The same Save sent twice at the same moment: the other one won.
        earlier = ClientReceipt.internal.filter(idempotency_key=idempotency_key).first() if idempotency_key else None
        if earlier is None:
            raise
        return earlier, True
    return receipt, False


def apply_credit(user, client, currency, allocations):
    """Split the client's unused credit onto invoices, oldest receipt first."""
    currency = str(currency or "").upper()
    with transaction.atomic():
        receipts = list(
            ClientReceipt.internal.select_for_update()
            .filter(client=client, currency=currency, cancelled_at__isnull=True)
            .order_by("receipt_date", "created_at")
        )
        pool = [[receipt, receipt.unallocated()] for receipt in receipts]
        available = sum((left for _, left in pool), ZERO)
        splits = _clean_splits(client, currency, allocations)
        if not splits:
            raise ValueError("Enter at least one amount to apply.")
        if sum((a for _, a in splits), ZERO) > available:
            raise ValueError(f"Only {available:,.2f} {currency} of credit is available.")
        for invoice, amount in splits:
            for slot in pool:
                if amount <= 0:
                    break
                take = min(slot[1], amount)
                if take > 0:
                    _pay(slot[0], invoice, take, user)
                    slot[1] -= take
                    amount -= take
                    invoice.refresh_from_db()
    return credit(client, currency)


def cancel_receipt(user, receipt, reason):
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Give the reason for cancelling.")
    with transaction.atomic():
        receipt = ClientReceipt.internal.select_for_update().get(pk=receipt.pk)
        if receipt.is_cancelled:
            raise ValueError("This receipt is already cancelled.")
        for payment in receipt.allocations.select_related("invoice", "trip_payment"):
            payment.soft_delete(changed_by=user)
            trip_payment = payment.trip_payment
            if trip_payment is not None and trip_payment.payment_status != "cancelled":
                trip_payment.payment_status = "cancelled"
                trip_payment.save(update_fields=["payment_status", "updated_at"])
            payment.invoice.update_status_from_payments()
        receipt.cancelled_at = timezone.now()
        receipt.cancelled_by = user
        receipt.cancel_reason = reason
        receipt.save(update_fields=["cancelled_at", "cancelled_by", "cancel_reason", "updated_at"])
    return receipt


def _source_of(invoice):
    if invoice.clearance_file_id:
        return {"source": "clearance", "source_id": str(invoice.clearance_file_id),
                "ref": invoice.clearance_file.file_ref}
    if invoice.trip_id:
        return {"source": "transport", "source_id": str(invoice.trip_id), "ref": invoice.trip.reference}
    return {"source": None, "source_id": None, "ref": None}


def serialize_open_invoice(invoice):
    return {
        "id": str(invoice.id),
        "invoice_number": invoice.invoice_number,
        **_source_of(invoice),
        "invoice_date": invoice.invoice_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "total_amount": str(invoice.total_amount),
        "outstanding_amount": str(invoice.outstanding_amount),
    }


def serialize_receipt(receipt):
    recorder = receipt.recorded_by
    return {
        "id": str(receipt.id),
        "receipt_number": receipt.receipt_number,
        "client": str(receipt.client_id),
        "client_name": receipt.client.name if receipt.client_id else None,
        "currency": receipt.currency,
        "amount": str(receipt.amount),
        "unallocated": str(receipt.unallocated()),
        "receipt_date": receipt.receipt_date.isoformat(),
        "payment_method": receipt.payment_method,
        "reference": receipt.reference,
        "notes": receipt.notes,
        "recorded_by": (recorder.get_full_name() or recorder.email) if recorder else None,
        "recorded_at": receipt.created_at.isoformat() if receipt.created_at else None,
        "cancelled": receipt.is_cancelled,
        "cancelled_at": receipt.cancelled_at.isoformat() if receipt.cancelled_at else None,
        "cancel_reason": receipt.cancel_reason,
        "allocations": [
            {"invoice": str(p.invoice_id), "invoice_number": p.invoice.invoice_number, "amount": str(p.amount),
             **_source_of(p.invoice)}
            for p in receipt.allocations.select_related("invoice__clearance_file", "invoice__trip")
        ],
    }
