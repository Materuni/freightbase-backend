"""Report type registry — each entry is a (display name, builder). A
builder takes no arguments (it always runs against whatever tenant schema
the connection is already switched to) and returns (headers, rows), rows
being lists of plain values in header order. Deliberately simple: CSV only,
synchronous — no PDF/Excel rendering or Celery queue, since every report
here is a straightforward table dump that runs in well under a second."""


def _clients():
    from apps.directory.models import Client
    headers = ["Name", "Email", "Phone", "TIN", "Service type", "City", "Status"]
    rows = [[c.name, c.email, c.phone, c.tin_number, c.service_type, c.city, c.status]
            for c in Client.objects.all()]
    return headers, rows


def _vehicles():
    from apps.fleet.models import Vehicle
    headers = ["Name", "Plate number", "Type", "Manufacturer", "Model", "Year", "Operational status"]
    rows = [[v.name, v.plate_number, v.vehicle_type, v.manufacturer, v.model, v.year, v.operational_status]
            for v in Vehicle.objects.all()]
    return headers, rows


def _trips():
    from apps.operations.models import Trip
    headers = ["Reference", "Client", "Origin", "Destination", "Direction", "Departure date", "Trip status"]
    rows = [[t.reference, t.client.name, t.origin, t.destination, t.direction, t.departure_date, t.trip_status]
            for t in Trip.objects.select_related("client").all()]
    return headers, rows


def _clearance_files():
    from apps.operations.models import ClearanceFile
    headers = ["File #", "Client", "Type", "Priority", "File status", "Workflow", "Current stage"]
    rows = [
        [f.file_number, f.client.name, f.file_type, f.priority, f.file_status,
         f.workflow_type.name if f.workflow_type else "", f.current_stage.name if f.current_stage else ""]
        for f in ClearanceFile.objects.select_related("client", "workflow_type", "current_stage").all()
    ]
    return headers, rows


def _invoices():
    from apps.finance.models import Invoice
    headers = ["Invoice #", "Client", "Type", "Status", "Invoice date", "Due date", "Currency", "Total"]
    rows = [
        [i.invoice_number, i.client.name, i.invoice_type, i.invoice_status, i.invoice_date, i.due_date,
         i.currency, i.total_amount]
        for i in Invoice.objects.select_related("client").all()
    ]
    return headers, rows


def _cash_requests():
    from apps.cash.models import CashRequest
    headers = ["Request #", "Requested by", "Description", "Amount requested", "Amount approved",
               "Amount paid", "Approval status", "Payment status"]
    rows = [
        [c.request_number, c.requested_by.username, c.description, c.amount_requested,
         c.amount_approved, c.amount_paid, c.approval_status, c.payment_status]
        for c in CashRequest.objects.select_related("requested_by").all()
    ]
    return headers, rows


def _bond_files():
    from apps.bond.models import InBondFile
    headers = ["Reference", "Client", "B/L number", "Units", "Chassis", "Released", "Exited", "Close status"]
    rows = [
        [f.reference_number, f.client.name, f.bl_number, f.number_of_units,
         f.chassis_count, f.released_count, f.exited_count, f.close_status]
        for f in InBondFile.objects.select_related("client").all()
    ]
    return headers, rows


REPORT_TYPES = {
    "directory.clients": ("Clients", _clients),
    "fleet.vehicles": ("Fleet vehicles", _vehicles),
    "operations.trips": ("Trips", _trips),
    "operations.clearance_files": ("Clearance files", _clearance_files),
    "finance.invoices": ("Invoices", _invoices),
    "cash.requests": ("Cash requests", _cash_requests),
    "bond.inbond_files": ("Bond files", _bond_files),
}
