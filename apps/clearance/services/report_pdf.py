"""Minimal PDF builder for clearance certificates — no extra dependency."""
from datetime import datetime


def _escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def _wrap(text: str, width: int = 90) -> list[str]:
    raw = (text or "").replace("\r", "").split("\n")
    out = []
    for paragraph in raw:
        words = paragraph.split()
        if not words:
            out.append("")
            continue
        line = words[0]
        for word in words[1:]:
            candidate = f"{line} {word}"
            if len(candidate) <= width:
                line = candidate
            else:
                out.append(line)
                line = word
        out.append(line)
    return out or [""]


def render_text_pdf(title: str, lines: list[str]) -> bytes:
    """Build a simple multi-page Helvetica PDF from wrapped text lines."""
    page_width, page_height = 612, 792
    margin_left, top = 50, 740
    leading = 14
    max_lines = 48

    wrapped = []
    wrapped.extend(_wrap(title, 70))
    wrapped.append("")
    wrapped.append(f"Generated {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    wrapped.append("")
    for line in lines:
        wrapped.extend(_wrap(line, 92))

    pages: list[list[str]] = []
    for i in range(0, len(wrapped), max_lines):
        pages.append(wrapped[i:i + max_lines])
    if not pages:
        pages = [[title]]

    objects = ["dummy"]  # 1-indexed
    page_ids = []

    font_obj = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects.append(font_obj)
    font_id = len(objects)

    content_ids = []
    for page_lines in pages:
        y = top
        stream_lines = ["BT", "/F1 12 Tf", f"{margin_left} {y} Td"]
        first = True
        for text in page_lines:
            if not first:
                stream_lines.append(f"0 -{leading} Td")
            first = False
            stream_lines.append(f"({_escape(text)}) Tj")
        stream_lines.append("ET")
        stream = "\n".join(stream_lines).encode("latin-1", "replace")
        content = f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream"
        objects.append(content)
        content_ids.append(len(objects))

    for content_id in content_ids:
        page = (
            f"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
        )
        objects.append(page)
        page_ids.append(len(objects))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    pages_obj = f"<< /Type /Pages /Count {len(page_ids)} /Kids [{kids}] >>"
    objects.append(pages_obj)
    pages_id = len(objects)
    for i, pid in enumerate(page_ids):
        objects[pid] = objects[pid].replace("/Parent 0 0 R", f"/Parent {pages_id} 0 R")

    catalog = f"<< /Type /Catalog /Pages {pages_id} 0 R >>"
    objects.append(catalog)
    catalog_id = len(objects)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects[1:], start=1):
        offsets.append(len(out))
        if isinstance(obj, bytes):
            out.extend(f"{i} 0 obj\n".encode("latin-1"))
            out.extend(obj)
            out.extend(b"\nendobj\n")
        else:
            out.extend(f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1"))
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects)}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects)} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def clearance_certificate_lines(file) -> list[str]:
    latest = file.operational_status_events.select_related("status").first()
    return [
        f"File number: {file.file_ref}",
        f"Client: {file.client.name if file.client_id else '—'}",
        f"Bill of lading: {file.bl_number or '—'}",
        f"Type: {file.file_type.name if file.file_type_id else '—'}",
        f"Sub type: {file.clearance_sub_type.name if file.clearance_sub_type_id else '—'}",
        f"PAD: {file.file_reference_pad or '—'}",
        f"TANSAD: {file.file_reference_tansad or '—'}",
        f"Invoice: {file.client_invoice_number or '—'}",
        f"Container / chassis: {file.container_or_chasis or '—'}",
        f"Workflow status: {file.file_status}",
        f"Clearance status: {latest.status.name if latest else '—'}",
        f"ETA: {file.opened_date or '—'}",
        f"Vessel arrived: {file.vessel_arrived_on or '—'}",
        "",
        "Description:",
        file.description or "—",
        "",
        "Status history:",
    ]
    events = list(file.operational_status_events.select_related("status", "changed_by").all()[:25])
    if not events:
        lines.append("- None")
    else:
        for e in events:
            note = f"  ({e.rejection_notes})" if e.rejection_notes else ""
            who = e.changed_by.display_name if e.changed_by_id else "system"
            when = e.created_at.strftime("%d/%m/%Y %H:%M") if e.created_at else ""
            status_name = e.status.name if e.status_id else "—"
            lines.append(f"- {status_name}  {who}  {when}{note}")
    return lines


def financial_report_lines(file, cash_requests) -> list[str]:
    lines = [
        f"File number: {file.file_ref}",
        f"Client: {file.client.name if file.client_id else '—'}",
        f"Currency: {file.currency}",
        f"Agreed quote: {file.quotation_agreed}",
        f"Agency fee: {file.agency_fee}",
        f"Debt note: {file.debt_note}",
        f"Estimated rate ($): {file.dollar_rate if file.dollar_rate is not None else '—'}",
        "",
        "Linked cash requests:",
    ]
    if not cash_requests:
        lines.append("- None")
        return lines
    paid_by_currency = {}
    for cr in cash_requests:
        lines.append(
            f"- {cr.request_number}  {cr.category.name if cr.category_id else '—'}  "
            f"{cr.currency} {cr.amount_requested}  payment={cr.payment_status}  approval={cr.approval_status}"
        )
        if (cr.payment_status or "").lower() in ("paid", "partially_paid"):
            paid_by_currency[cr.currency] = paid_by_currency.get(cr.currency, 0) + float(cr.amount_paid or cr.amount_requested or 0)
    lines.append("")
    lines.append("Total paid:")
    if paid_by_currency:
        for cur, total in sorted(paid_by_currency.items()):
            lines.append(f"- {cur} {total:,.2f}")
    else:
        lines.append("- —")
    return lines
