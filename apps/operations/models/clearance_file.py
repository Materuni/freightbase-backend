from datetime import timedelta

from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel


class ClearanceFile(StatusModel):
    """A customs clearance job for a client (import/export file). Tenant-scoped."""
    FILE_TYPES = [("import", "Import"), ("export", "Export"), ("exbond", "Ex-bond"),
                  ("transit", "Transit"), ("bond", "Bond")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    PRIORITY = [("standard", "Standard"), ("high", "High"), ("urgent", "Urgent")]
    FILE_STATUS = [("opened", "Opened"), ("assigned", "Assigned"), ("submitted", "Submitted"),
                   ("pending", "Pending"), ("under_finance", "Under Finance"), ("closed", "Closed")]

    file_number = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="clearance_files")
    file_type = models.CharField(max_length=20, choices=FILE_TYPES)
    bl_number = models.CharField(max_length=100, blank=True, help_text="Bill of lading number")
    origin = models.CharField(max_length=150, blank=True)
    destination = models.CharField(max_length=150, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    priority = models.CharField(max_length=20, choices=PRIORITY, default="standard")
    file_status = models.CharField(max_length=20, choices=FILE_STATUS, default="opened")
    opened_date = models.DateField(null=True, blank=True)

    # Stage-based workflow (optional — a file can stay in the plain
    # file_status lifecycle above if its tenant never sets up a workflow type).
    workflow_type = models.ForeignKey("operations.ClearanceWorkflowType", null=True, blank=True, on_delete=models.SET_NULL, related_name="clearance_files")
    current_stage = models.ForeignKey("operations.ClearanceStage", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stage_due_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_clearance_files")

    def __str__(self):
        return self.file_number

    def _enter_stage(self, stage, user, notes=""):
        from apps.operations.models import ClearanceStatusEvent

        self.current_stage = stage
        self.stage_due_at = timezone.now() + timedelta(hours=stage.sla_hours) if stage and stage.sla_hours else None
        if stage is None:
            self.file_status = "closed"
        self.save(update_fields=["current_stage", "stage_due_at", "file_status", "updated_at"])
        ClearanceStatusEvent.objects.create(file=self, stage=stage, changed_by=user, notes=notes)

    def start_workflow(self, workflow_type, user):
        first = workflow_type.stages.filter(status="active").order_by("order").first()
        self.workflow_type = workflow_type
        self.file_status = "assigned" if self.file_status == "opened" else self.file_status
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
        self.save(update_fields=["assigned_to", "updated_at"])
