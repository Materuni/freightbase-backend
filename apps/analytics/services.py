import csv
import io

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.analytics.models import ReportJob
from apps.analytics.registry import REPORT_TYPES


def run_report(job: ReportJob) -> ReportJob:
    """Synchronous by design (see registry.py) — no queue to poll, the
    caller gets a completed-or-failed job back from the same request."""
    entry = REPORT_TYPES.get(job.report_type)
    if entry is None:
        job.status = "failed"
        job.error_message = f"Unknown report type '{job.report_type}'."
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at", "updated_at"])
        return job

    _, builder, _meta = entry
    try:
        headers, rows = builder(job.filters_json or {})
    except Exception as exc:  # noqa: BLE001 — surfaced to the requester, not swallowed
        job.status = "failed"
        job.error_message = str(exc)
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at", "updated_at"])
        return job

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)

    job.file.save(f"{job.report_type.replace('.', '_')}.csv", ContentFile(buf.getvalue().encode("utf-8")), save=False)
    job.row_count = len(rows)
    job.status = "completed"
    job.completed_at = timezone.now()
    job.save()
    return job
