from django.db import models
from apps.core.models import StatusModel, TimeStampedModel


class ClearanceWorkflowType(StatusModel):
    """A named, tenant-defined clearance process — e.g. 'Import, Full
    Container' or 'Export, Documentation Only' — each with its own ordered
    stage list and per-stage SLA. Dynamic so no code change is needed to add
    a new process shape."""

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ClearanceStage(StatusModel):
    """One step in a workflow type's pipeline, in order. sla_hours drives
    the due-date shown on the file once it enters this stage."""

    workflow_type = models.ForeignKey(ClearanceWorkflowType, on_delete=models.CASCADE, related_name="stages")
    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)
    sla_hours = models.PositiveIntegerField(null=True, blank=True, help_text="Hours allowed in this stage before it's overdue")

    class Meta:
        ordering = ["workflow_type", "order"]
        unique_together = ("workflow_type", "order")

    def __str__(self):
        return f"{self.workflow_type.name} — {self.name}"


class ClearanceStatusEvent(TimeStampedModel):
    """Immutable audit trail entry — every stage move, assignment and note
    on a clearance file, in order. What the file's timeline view is built from."""

    file = models.ForeignKey("operations.ClearanceFile", on_delete=models.CASCADE, related_name="status_events")
    stage = models.ForeignKey(ClearanceStage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)
    changed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.file} -> {self.stage or 'closed'}"
