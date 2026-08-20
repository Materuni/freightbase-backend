"""Default operational departments for a new tenant.

Clearance transfers route Declaration → Operations → Finance. Without these
lanes, a new workspace has nowhere to send a file.
"""

DEFAULT_DEPARTMENTS = [
    {"name": "Declaration", "code": "DECL", "category": "declaration"},
    {"name": "Operations", "code": "OPS", "category": "operations"},
    {"name": "Finance", "code": "FIN", "category": "finance"},
]

DEFAULT_FINANCE_JOBS = [
    {"name": "Cashier", "can_process_payments": True},
    {"name": "Accountant", "can_process_payments": False},
]


def seed_operational_departments(Department=None):
    """Idempotent. Pass a historical model from a data migration, or omit to use the live model."""
    if Department is None:
        from apps.departments.models import Department

    created = []
    for row in DEFAULT_DEPARTMENTS:
        obj, _ = Department.objects.get_or_create(
            name=row["name"],
            defaults={
                "code": row["code"],
                "category": row["category"],
                "status": "active",
            },
        )
        created.append(obj)
    return created


def seed_finance_job_titles(Department=None, JobCategory=None):
    """Cashier (may pay) and Accountant (pay off until the tenant turns it on).

    Idempotent. Does not overwrite `can_process_payments` on an existing row —
    a workspace that already enabled Accountant keeps that choice.
    """
    if Department is None:
        from apps.departments.models import Department
    if JobCategory is None:
        from apps.departments.models import JobCategory

    finance = (
        Department.objects.filter(name="Finance").first()
        or Department.objects.filter(category="finance").first()
    )
    if not finance:
        return []

    created = []
    for row in DEFAULT_FINANCE_JOBS:
        obj, _ = JobCategory.objects.get_or_create(
            department=finance,
            name=row["name"],
            defaults={
                "can_process_payments": row["can_process_payments"],
                "status": "active",
            },
        )
        created.append(obj)
    return created
