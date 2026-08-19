"""Default clearance type catalog for a new tenant.

Uses Thosma production-style names (Sea Import, Air Import, Direct, Exbond)
so a workspace can create files on day one without empty dropdowns.
"""

DEFAULT_FILE_TYPES = [
    {"name": "Sea Import", "skip_operations": False},
    {"name": "Air Import", "skip_operations": False},
    {"name": "Direct", "skip_operations": False},
    {"name": "Exbond", "skip_operations": True},
    {"name": "Transit", "skip_operations": False},
    {"name": "Bond", "skip_operations": False},
    {"name": "Reexport", "skip_operations": True},
]

DEFAULT_SUB_TYPES = {
    "Sea Import": ["FCL", "LCL", "Loose cargo"],
    "Air Import": ["FCL", "LCL", "Loose cargo"],
    "Direct": ["Regular"],
    "Exbond": ["Regular", "Expedited", "Container"],
    "Bond": ["Storage", "Transit Bond", "General"],
    "Transit": ["TIR", "Carnet", "Customs Transit"],
    "Reexport": ["Regular", "Container"],
}


def seed_clearance_file_type_catalog(ClearanceFileType=None, ClearanceSubFileType=None):
    """Idempotent. Pass historical models from a data migration, or omit to use live models."""
    if ClearanceFileType is None or ClearanceSubFileType is None:
        from apps.clearance.models import ClearanceFileType, ClearanceSubFileType

    created_types = []
    for row in DEFAULT_FILE_TYPES:
        skip = row["skip_operations"]
        obj, created = ClearanceFileType.objects.get_or_create(
            name=row["name"],
            defaults={
                "skip_operations_stage": skip,
                "direct_to_finance_from_declaration": skip,
                "status": "active",
            },
        )
        if not created and skip and (
            not obj.skip_operations_stage or not obj.direct_to_finance_from_declaration
        ):
            obj.skip_operations_stage = True
            obj.direct_to_finance_from_declaration = True
            obj.save(update_fields=[
                "skip_operations_stage", "direct_to_finance_from_declaration", "updated_at",
            ])
        created_types.append(obj)

        for sub_name in DEFAULT_SUB_TYPES.get(row["name"], []):
            ClearanceSubFileType.objects.get_or_create(
                clearance_file_type=obj,
                name=sub_name,
                defaults={"status": "active"},
            )

    return created_types
