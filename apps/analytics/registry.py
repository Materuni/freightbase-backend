"""Report type registry — each entry is a (display name, builder, meta). A
builder takes a `filters` dict (date_from/date_to/status, all optional) and
returns (headers, rows), rows being lists of plain values in header order.
Deliberately simple: CSV only, synchronous — no PDF/Excel rendering or
Celery queue, since every report here is a straightforward filtered table
dump that runs in well under a second."""


def _apply(qs, filters, *, date_field=None, status_field=None):
    if date_field:
        if filters.get("date_from"):
            qs = qs.filter(**{f"{date_field}__gte": filters["date_from"]})
        if filters.get("date_to"):
            qs = qs.filter(**{f"{date_field}__lte": filters["date_to"]})
    if status_field and filters.get("status"):
        qs = qs.filter(**{status_field: filters["status"]})
    return qs


def _clients(filters):
    from apps.directory.models import Client
    qs = _apply(Client.objects.all(), filters, date_field="created_at", status_field="service_type")
    headers = ["Name", "Email", "Phone", "TIN", "Service type", "City", "Status"]
    rows = [[c.name, c.email, c.phone, c.tin_number, c.service_type, c.city, c.status] for c in qs]
    return headers, rows


def _vehicles(filters):
    from apps.fleet.models import Vehicle
    qs = _apply(Vehicle.objects.all(), filters, date_field="created_at", status_field="operational_status")
    headers = ["Name", "Plate number", "Type", "Manufacturer", "Model", "Year", "Operational status"]
    rows = [[v.name, v.plate_number, v.vehicle_type, v.manufacturer, v.model, v.year, v.operational_status] for v in qs]
    return headers, rows


def _trips(filters):
    from apps.transportation.models import Trip
    qs = _apply(Trip.objects.select_related("client"), filters, date_field="departure_date", status_field="trip_status")
    headers = ["Reference", "Client", "Origin", "Destination", "Direction", "Departure date", "Trip status"]
    rows = [[t.reference, t.client.name, t.origin, t.destination, t.direction, t.departure_date, t.trip_status] for t in qs]
    return headers, rows


def _clearance_files(filters):
    from apps.clearance.models import ClearanceFile
    qs = _apply(
        ClearanceFile.objects.select_related("client", "file_type", "workflow_type", "current_stage"),
        filters, date_field="opened_date", status_field="file_status",
    )
    headers = ["File #", "Client", "Type", "Priority", "File status", "Workflow", "Current stage"]
    rows = [
        [f.file_number, f.client.name, f.file_type.name if f.file_type else "", f.priority, f.file_status,
         f.workflow_type.name if f.workflow_type else "", f.current_stage.name if f.current_stage else ""]
        for f in qs
    ]
    return headers, rows


def _invoices(filters):
    from apps.finance.models import Invoice
    qs = _apply(Invoice.objects.select_related("client"), filters, date_field="invoice_date", status_field="invoice_status")
    headers = ["Invoice #", "Client", "Type", "Status", "Invoice date", "Due date", "Currency", "Total"]
    rows = [
        [i.invoice_number, i.client.name, i.invoice_type, i.invoice_status, i.invoice_date, i.due_date,
         i.currency, i.total_amount]
        for i in qs
    ]
    return headers, rows


def _cash_requests(filters):
    from apps.cash.models import CashRequest
    qs = _apply(CashRequest.objects.select_related("requested_by"), filters, date_field="created_at", status_field="approval_status")
    headers = ["Request #", "Requested by", "Description", "Amount requested", "Amount approved",
               "Amount paid", "Approval status", "Payment status"]
    rows = [
        [c.request_number, c.requested_by.email, c.description, c.amount_requested,
         c.amount_approved, c.amount_paid, c.approval_status, c.payment_status]
        for c in qs
    ]
    return headers, rows


def _bond_files(filters):
    from apps.bond.models import InBondFile
    qs = _apply(InBondFile.objects.select_related("client"), filters, date_field="created_at", status_field="close_status")
    headers = ["Reference", "Client", "B/L number", "Units", "Chassis", "Released", "Exited", "Close status"]
    rows = [
        [f.reference_number, f.client.name, f.bl_number, f.number_of_units,
         f.chassis_count, f.released_count, f.exited_count, f.close_status]
        for f in qs
    ]
    return headers, rows


def _letters(filters):
    from apps.letters.models import Letter
    qs = _apply(Letter.objects.select_related("sent_to", "category"), filters, date_field="letter_date", status_field="approval_status")
    headers = ["Reference", "Subject", "Sent to", "Category", "Language", "Approval status", "Letter date"]
    rows = [
        [l.reference_number, l.subject, l.sent_to.name, l.category.name, l.language, l.approval_status, l.letter_date]
        for l in qs
    ]
    return headers, rows


REPORT_TYPES = {
    "directory.clients": ("Clients", _clients, {
        "has_date_filter": True,
        "status_options": [{"value": "clearance", "label": "Clearance"}, {"value": "transport", "label": "Transport"}, {"value": "both", "label": "Both"}],
    }),
    "fleet.vehicles": ("Fleet vehicles", _vehicles, {
        "has_date_filter": True,
        "status_options": [{"value": "available", "label": "Available"}, {"value": "assigned", "label": "Assigned"},
                            {"value": "on_trip", "label": "On Trip"}, {"value": "maintenance", "label": "Maintenance"},
                            {"value": "out_of_service", "label": "Out of Service"}],
    }),
    "transportation.trips": ("Trips", _trips, {
        "has_date_filter": True,
        "status_options": [{"value": "planned", "label": "Planned"}, {"value": "assigned", "label": "Assigned"},
                            {"value": "in_transit", "label": "In Transit"}, {"value": "delivered", "label": "Delivered"},
                            {"value": "completed", "label": "Completed"}, {"value": "cancelled", "label": "Cancelled"}],
    }),
    "clearance.clearance_files": ("Clearance files", _clearance_files, {
        "has_date_filter": True,
        "status_options": [{"value": "Opened", "label": "Opened"}, {"value": "Not Assigned", "label": "Not Assigned"},
                            {"value": "Sent", "label": "Sent"}, {"value": "Assigned", "label": "Assigned"},
                            {"value": "Submitted", "label": "Submitted"}, {"value": "Pending", "label": "Pending"},
                            {"value": "Pending_under_finance", "label": "Pending under Finance"},
                            {"value": "Pending_under_md", "label": "Pending under MD"},
                            {"value": "Closed", "label": "Closed"}],
    }),
    "finance.invoices": ("Invoices", _invoices, {
        "has_date_filter": True,
        "status_options": [{"value": "draft", "label": "Draft"}, {"value": "sent", "label": "Sent"},
                            {"value": "partially_paid", "label": "Partially Paid"}, {"value": "paid", "label": "Paid"},
                            {"value": "overdue", "label": "Overdue"}, {"value": "cancelled", "label": "Cancelled"}],
    }),
    "cash.requests": ("Cash requests", _cash_requests, {
        "has_date_filter": True,
        "status_options": [{"value": "pending", "label": "Pending"}, {"value": "approved", "label": "Approved"},
                            {"value": "rejected", "label": "Rejected"}],
    }),
    "bond.inbond_files": ("Bond files", _bond_files, {
        "has_date_filter": True,
        "status_options": [{"value": "pending", "label": "Pending"}, {"value": "closed", "label": "Closed"}],
    }),
    "letters.letters": ("Letters", _letters, {
        "has_date_filter": True,
        "status_options": [{"value": "pending", "label": "Pending"}, {"value": "approved", "label": "Approved"},
                            {"value": "rejected", "label": "Rejected"}, {"value": "sent", "label": "Sent"}],
    }),
}
