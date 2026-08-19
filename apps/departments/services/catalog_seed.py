"""Default operational departments for a new tenant.

Clearance transfers route Declaration → Operations → Finance. Without these
lanes, a new workspace has nowhere to send a file.
"""

DEFAULT_DEPARTMENTS = [
    {"name": "Declaration", "code": "DECL", "category": "declaration"},
    {"name": "Operations", "code": "OPS", "category": "operations"},
    {"name": "Finance", "code": "FIN", "category": "finance"},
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
