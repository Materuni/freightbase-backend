"""Manage the clearance status list (Thosmamis "Manage statuses").

Thosmamis made one status belong to every desk that uses it. Freightbase keeps
one ClearanceStatusCatalog row per (name, department_type) -- the transfer and
status code filters by department_type -- so a "status" here is the group of rows
sharing a name, and editing its departments adds rows or switches them off.

Statuses are never deleted, only switched off (archived): history events point
at them. Archived rows drop out of the Update status list (it reads the
`internal` manager) but stay on every file's history."""
from django.db import transaction
from django.db.models import Count, Max

from apps.clearance.models import ClearanceStatusCatalog
from apps.clearance.models.clearance_operational_status import DEPARTMENT_TYPE_CHOICES
from apps.core.models import StatusChoices

DEPARTMENTS = [code for code, _ in DEPARTMENT_TYPE_CHOICES]


def _key(name: str) -> str:
    return " ".join((name or "").split()).lower()


def _rows():
    return (ClearanceStatusCatalog.all_objects.exclude(status=StatusChoices.DELETED)
            .annotate(events_count=Count("events")))


def grouped():
    groups = {}
    for row in _rows().order_by("sort_order", "name"):
        g = groups.setdefault(_key(row.name), {
            "key": _key(row.name), "name": row.name, "departments": [], "switched_off_departments": [],
            "events_count": 0, "created_at": row.created_at, "sort_order": row.sort_order,
        })
        (g["departments"] if row.status == StatusChoices.ACTIVE else g["switched_off_departments"]).append(row.department_type)
        g["events_count"] += row.events_count
        if row.created_at and row.created_at < g["created_at"]:
            g["created_at"] = row.created_at
    out = []
    for g in groups.values():
        g["active"] = bool(g["departments"])
        g["departments"] = [d for d in DEPARTMENTS if d in g["departments"]]
        g["switched_off_departments"] = [d for d in DEPARTMENTS if d in g["switched_off_departments"]]
        g["created_at"] = g["created_at"].isoformat() if g["created_at"] else None
        out.append(g)
    return out


def _clean(name, departments):
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("Enter the status name.")
    if len(name) > 100:
        raise ValueError("Keep the name under 100 characters.")
    departments = [d for d in DEPARTMENTS if d in (departments or [])]
    if not departments:
        raise ValueError("Pick at least one department.")
    return name, departments


def _group_rows(key):
    return [r for r in ClearanceStatusCatalog.all_objects.exclude(status=StatusChoices.DELETED) if _key(r.name) == key]


@transaction.atomic
def save(name, departments, *, original_name=None, user=None):
    """Create a status, or (with original_name) rename it and set its departments."""
    name, departments = _clean(name, departments)
    target = _key(name)
    source = _key(original_name) if original_name else target
    if target != source and _group_rows(target):
        raise ValueError(f'A status called "{name}" already exists.')
    rows = {r.department_type: r for r in _group_rows(source)}
    if original_name is None and any(r.status == StatusChoices.ACTIVE for r in rows.values()):
        raise ValueError(f'A status called "{name}" already exists.')
    next_order = (ClearanceStatusCatalog.all_objects.aggregate(m=Max("sort_order"))["m"] or 0) + 1
    for dept in DEPARTMENTS:
        row = rows.get(dept)
        if dept in departments:
            if row is None:
                ClearanceStatusCatalog.objects.create(name=name, department_type=dept, sort_order=next_order)
                continue
            fields = []
            if row.name != name:
                row.name = name
                fields.append("name")
            if fields:
                row.save(update_fields=fields + ["updated_at"])
            if row.status != StatusChoices.ACTIVE:
                row.activate(changed_by=user)
        elif row is not None:
            if row.name != name:
                row.name = name
                row.save(update_fields=["name", "updated_at"])
            if row.status == StatusChoices.ACTIVE:
                row.archive(changed_by=user)
    return next(g for g in grouped() if g["key"] == target)


@transaction.atomic
def switch(name, on: bool, *, user=None):
    rows = _group_rows(_key(name))
    if not rows:
        raise LookupError("That status was not found.")
    for row in rows:
        if on and row.status != StatusChoices.ACTIVE:
            row.activate(changed_by=user)
        elif not on and row.status == StatusChoices.ACTIVE:
            row.archive(changed_by=user)
    return next(g for g in grouped() if g["key"] == _key(name))
