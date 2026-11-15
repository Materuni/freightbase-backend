"""Default clearance catalogs for a new tenant.

Mirrors Thosma production names (queried from thosmamisdb), not the
placeholder Exbond/Bond/Transit-only migrations.
"""

DEFAULT_FILE_TYPES = [
    {"name": "Sea Import", "skip_operations": False},
    {"name": "Air Import", "skip_operations": False},
    {"name": "By Road", "skip_operations": False},
    {"name": "Bond", "skip_operations": False},
    {"name": "Bond Transfer", "skip_operations": False},
    {"name": "Exbond", "skip_operations": True},
    {"name": "Export/Reexport", "skip_operations": True},
    {"name": "Post Entry", "skip_operations": False},
    {"name": "Transit", "skip_operations": False},
]

DEFAULT_SUB_TYPES = {
    "Sea Import": ["Bond", "Direct"],
    "Bond": ["General", "Storage", "Transit Bond"],
    "Exbond": ["Container", "Expedited", "Regular"],
    "Transit": ["Carnet", "Customs Transit", "TIR"],
}

# Operational order (not A–Z). Names match Thosma production exactly.
DEFAULT_STATUS_CATALOG = [
    ("Secretary", "PENDING DOCUMENTS"),
    ("Secretary", "TO LODGE DOCUMENT"),
    ("Secretary", "DOCUMENTS RECEIVED"),
    ("Declaration", "AWAIT VESSEL TO ARRIVE"),
    ("Declaration", "AWAIT VESSEL TO BERTH"),
    ("Declaration", "VESSEL IS DISCHARGING"),
    ("Declaration", "VESSEL DISCHARGING END"),
    ("Declaration", "AWAIT PERMITS"),
    ("Declaration", "AWAIT SCT ENTRY"),
    ("Declaration", "DOCUMENT LODGED CUSTOMS"),
    ("Declaration", "SUBJECTED TO PRE-VERIFICATION"),
    ("Declaration", "AWAIT ASSESSMENT"),
    ("Declaration", "ASSESSMENT ISSUED"),
    ("Declaration", "ASSESSMENT ISSUED ACCEPTED"),
    ("Declaration", "ASSESSMENT ISSUED REJECTED"),
    ("Declaration", "CANCELLATION OF DOCUMENT"),
    ("Declaration", "RELEASED"),
    ("Declaration", "DELIVERED"),
    ("Declaration", "REGISTRATION CARD DELIVERED"),
    ("Operation", "AWAIT DELIVERY ORDER"),
    ("Operation", "CHANGING BL STATUS"),
    ("Operation", "BL AMMENDED"),
    ("Operation", "DUTY PAID"),
    ("Operation", "LOGDED FOR PORT CHARGES"),
    ("Operation", "TPA CHARGES ISSUED"),
    ("Operation", "TPA CHARGES PAID"),
    ("Operation", "ICD CHARGES ISSUED"),
    ("Operation", "ICD CHARGES PAID"),
    ("Operation", "PORT CHARGES PAID"),
    ("Operation", "AWAIT TPA/ICD/WAIVER"),
    ("Operation", "AWAIT CUSTOMS WAREHOUSE WAIVER"),
    ("Operation", "CONTAINER ON TRANSFER TO ICD"),
    ("Operation", "VESSEL IS DISCHARGING"),
    ("Operation", "BOOKED FOR VERIFICATION"),
    ("Operation", "UNDER VERIFICATION"),
    ("Operation", "QUERY NOTICE AFTER VERIFICATION"),
    ("Operation", "AMENDMENT DONE AFTER VERIFICATION"),
    ("Operation", "VERIFICATION DONE AWAIT RELEASE"),
    ("Operation", "AWAIT SCT ASSESMENT"),
    ("Operation", "BORDER CLEARANCE ON PROGRESS"),
    ("Operation", "TRUCKS ON TRANSIT TO BORDER"),
    ("Operation", "STRIPING OF CONTAINER"),
    ("Operation", "RELEASED"),
    ("Operation", "RELEASED AWAIT DELIVERY"),
    ("Operation", "RELEASED AWAIT REGISTRATION CARD"),
    ("Operation", "DELIVERY ON PROGRESS"),
    ("Operation", "DELIVERED"),
    ("Operation", "REGISTRATION CARD DELIVERED"),
    ("Finance", "PENDING"),
    ("Finance", "APPROVED"),
    ("Finance", "REJECTED"),
]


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


def seed_clearance_status_catalog(ClearanceStatusCatalog=None):
    """Idempotent. Adds Thosma production statuses and keeps operational sort order."""
    if ClearanceStatusCatalog is None:
        from apps.clearance.models import ClearanceStatusCatalog

    seeded = []
    for index, (department_type, name) in enumerate(DEFAULT_STATUS_CATALOG, start=1):
        defaults = {"status": "active"}
        if hasattr(ClearanceStatusCatalog, "sort_order"):
            defaults["sort_order"] = index
        # Every row, switched-off ones too: a status turned off on the Manage
        # statuses page stays off (and is not re-created, which would break the
        # unique name/department pair). _base_manager, not all_objects: a data
        # migration passes the historical model, which has no custom managers.
        obj, created = ClearanceStatusCatalog._base_manager.get_or_create(
            name=name,
            department_type=department_type,
            defaults=defaults,
        )
        if not created and hasattr(obj, "sort_order") and obj.sort_order != index:
            obj.sort_order = index
            fields = ["sort_order"]
            if hasattr(obj, "updated_at"):
                fields.append("updated_at")
            obj.save(update_fields=fields)
        seeded.append(obj)
    return seeded
