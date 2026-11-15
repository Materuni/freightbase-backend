from datetime import timedelta

from django.db import models, transaction
from django.db.models import Max
from django.utils import timezone
from apps.core.models import AuditedModel, StatusModel
from apps.sequences import registry as sequence_registry
from apps.sequences.services import current_year, next_number

FILE_SEQUENCE_KEY = "clearance_file"


class ClearanceFile(AuditedModel, StatusModel):
    """A customs clearance job for a client (import/export file). Tenant-scoped."""
    # Pre-Phase-C values, kept only so migration 0003's data step has a fixed
    # code->label mapping to seed ClearanceFileType from. Not used by the
    # model itself anymore -- file_type is a ClearanceFileType FK below.
    LEGACY_FILE_TYPES = [("import", "Import"), ("export", "Export"), ("exbond", "Ex-bond"),
                          ("transit", "Transit"), ("bond", "Bond")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    PRIORITY = [("standard", "Standard"), ("high", "High"), ("urgent", "Urgent")]
    # Workflow / transfer state — matches Thosmamis FILE_STATUS_CHOICES exactly.
    FILE_STATUS = [
        ("Opened", "Opened"),
        ("Not Assigned", "Not Assigned"),
        ("Sent", "Sent"),
        ("Assigned", "Assigned"),
        ("Submitted", "Submitted"),
        ("Pending", "Pending"),
        ("Pending_under_finance", "Pending under Finance"),
        ("Pending_under_md", "Pending under MD"),
        ("Closed", "Closed"),
        ("Delete", "Delete"),
    ]

    # Identity: number within the year, shown as "406/2026" — or "007/2026",
    # padded to three digits like trip numbers — in file_ref. The
    # same shape Thosmamis uses, so a clearing firm's files read the way
    # their paper files do. file_ref is stored (it never changes once given)
    # so lists can search and other modules can show it without rebuilding it.
    file_number = models.PositiveIntegerField(editable=False)
    file_year = models.PositiveSmallIntegerField(editable=False)
    file_ref = models.CharField(max_length=20, editable=False, db_index=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="clearance_files")
    description = models.TextField(blank=True)
    # Optional, SET_NULL -- matches Thosmamis's live ClearanceFile.clearance_file_type
    # exactly (null=True, blank=True, on_delete=SET_NULL), not a Freightbase invention.
    file_type = models.ForeignKey("clearance.ClearanceFileType", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_files")
    clearance_sub_type = models.ForeignKey("clearance.ClearanceSubFileType", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_files")
    bl_number = models.CharField(max_length=100, blank=True, help_text="Bill of lading number")
    origin = models.CharField(max_length=150, blank=True)
    destination = models.CharField(max_length=150, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    priority = models.CharField(max_length=20, choices=PRIORITY, default="standard")
    file_status = models.CharField(max_length=30, choices=FILE_STATUS, default="Opened")
    # Used as the file's ETA (expected arrival) by the list filter, the
    # Details card and the PDF report; the API also names it "eta".
    opened_date = models.DateField(null=True, blank=True)
    # When the vessel actually arrived (Thosmamis vessel_arrived_on), filled in later.
    vessel_arrived_on = models.DateField(null=True, blank=True)

    # Reference/identification fields (Thosmamis's ClearanceFile model, Phase B).
    file_reference_pad = models.CharField(max_length=250, blank=True)
    file_reference_tansad = models.CharField(max_length=250, blank=True)
    other_reference = models.CharField(max_length=250, blank=True)
    sub_client = models.CharField(max_length=250, blank=True)
    client_invoice_number = models.CharField(max_length=100, blank=True)
    container_or_chasis = models.TextField(blank=True)

    # Financial fields (Thosmamis's ClearanceFile model, Phase B). dollar_rate
    # has no default here -- Thosmamis defaults it to 2600 (a real, current
    # operating rate for their own single-tenant deployment), but this is a
    # multi-tenant platform where a fixed default would be right for no
    # tenant in particular; each tenant enters its own current rate per file.
    quotation_agreed = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    agency_fee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    debt_note = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    dollar_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    # Stage-based workflow (optional — a file can stay in the plain
    # file_status lifecycle above if its tenant never sets up a workflow type).
    workflow_type = models.ForeignKey("clearance.ClearanceWorkflowType", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_files")
    current_stage = models.ForeignKey("clearance.ClearanceStage", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stage_due_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_clearance_files")

    class Meta(StatusModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["file_year", "file_number"], name="clearance_file_number_unique_per_year"),
        ]

    def __str__(self):
        return self.file_ref

    @staticmethod
    def format_ref(number, year) -> str:
        return f"{number:03d}/{year}"

    @classmethod
    def highest_number_used(cls, year: int) -> int:
        """Highest file number on any file of that year — deleted and
        archived files included, since their numbers are never given again."""
        return cls.all_objects.filter(file_year=year).aggregate(m=Max("file_number"))["m"] or 0

    def save(self, *args, **kwargs):
        """A new file takes the next number of its year from the tenant's
        counter (apps.sequences), inside the same transaction as the insert:
        two files opened at the same moment get different numbers, and a
        failed insert gives its number back. A number passed in explicitly
        (an import of existing files) is kept as given."""
        if not self._state.adding:
            return super().save(*args, **kwargs)
        self.file_year = self.file_year or current_year()
        if self.dollar_rate is None:
            # Snapshot the workspace default rate. The file keeps this value even
            # if the default changes later; Finance edits the file's own rate.
            from apps.finance.models import ExchangeRateSetting
            self.dollar_rate = ExchangeRateSetting.current_tzs_per_usd()
        with transaction.atomic():
            if not self.file_number:
                self.file_number = next_number(FILE_SEQUENCE_KEY, self.file_year)
            self.file_ref = self.format_ref(self.file_number, self.file_year)
            return super().save(*args, **kwargs)

    def update_declaration_references(self, *, file_reference_pad=None, file_reference_tansad=None):
        """Set the Declaration-department reference numbers (PAD/TANSAD).
        Thosmamis's real equivalent (`ClearanceFileViewSet.update_declaration_references`,
        PATCH .../declaration-references/) has a stricter rule than Phase A's
        general holder gate: Declaration HOD may act before the first
        transfer, but once a transfer exists, only a Declaration **staff**
        holder may -- HOD is explicitly blocked post-transfer. Freightbase
        has no transfer-chain/staff-vs-HOD distinction (Phase A's
        `assigned_to` model is deliberately flatter -- see rules.md), so
        this reuses the same `CanActOnClearanceFile` gate as every other
        per-file action rather than modeling a holder sub-type Freightbase
        has no other use for. Documented simplification, not a missed rule."""
        fields = []
        if file_reference_pad is not None:
            self.file_reference_pad = file_reference_pad
            fields.append("file_reference_pad")
        if file_reference_tansad is not None:
            self.file_reference_tansad = file_reference_tansad
            fields.append("file_reference_tansad")
        if fields:
            self.save(update_fields=fields + ["updated_at"])

    def _enter_stage(self, stage, user, notes=""):
        from apps.clearance.models import ClearanceStatusEvent

        self.current_stage = stage
        self.stage_due_at = timezone.now() + timedelta(hours=stage.sla_hours) if stage and stage.sla_hours else None
        if stage is None:
            self.file_status = "Closed"
        self.save(update_fields=["current_stage", "stage_due_at", "file_status", "updated_at"])
        ClearanceStatusEvent.objects.create(file=self, stage=stage, changed_by=user, notes=notes)

    def start_workflow(self, workflow_type, user):
        first = workflow_type.stages.filter(status="active").order_by("order").first()
        self.workflow_type = workflow_type
        if self.file_status in ("Opened", "Not Assigned", "Sent"):
            self.file_status = "Assigned"
        self.save(update_fields=["workflow_type", "file_status", "updated_at"])
        self._enter_stage(first, user, notes=f"Started workflow: {workflow_type.name}")

    def advance_stage(self, user, notes=""):
        if not self.current_stage:
            return
        nxt = (
            self.current_stage.workflow_type.stages
            .filter(status="active", order__gt=self.current_stage.order)
            .order_by("order").first()
        )
        self._enter_stage(nxt, user, notes=notes)

    def assign(self, user):
        self.assigned_to = user
        if self.file_status in ("Opened", "Not Assigned", "Sent"):
            self.file_status = "Assigned"
        self.save(update_fields=["assigned_to", "file_status", "updated_at"])


sequence_registry.register(
    FILE_SEQUENCE_KEY, "Clearance files",
    highest_used=ClearanceFile.highest_number_used,
    format_number=ClearanceFile.format_ref,
)
