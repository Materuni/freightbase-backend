from django.db import models
from apps.core.models import StatusModel


class ClearanceFileType(StatusModel):
    """Tenant-defined clearance file type catalog (e.g. Import, Export,
    Ex-bond, Transit, Bond) — replaces the old fixed FILE_TYPES choices
    field on ClearanceFile so a tenant can add its own types without a code
    change, matching the same dynamic-catalog pattern already used for
    ClearanceWorkflowType.

    Thosmamis's real ClearanceFileType additionally carries two routing
    booleans, `skip_operations_stage`/`direct_to_finance_from_declaration`
    (confirmed live, seeded True for its "Exbond"/"Reexport" types — these
    are real, not hypothetical). Not ported as literal fields: Freightbase's
    `ClearanceWorkflowType`/`ClearanceStage` (Phase A) is already a dynamic,
    per-tenant-configurable stage list, so the same effect — an Exbond file
    skipping the Operations stage and going straight from Declaration to
    Finance — is already expressible today by defining a `ClearanceWorkflowType`
    whose stage list simply omits Operations, no boolean flags needed on
    this model. `default_workflow_type` (below) is what makes that the
    obvious default for a file created with this type."""

    name = models.CharField(max_length=100)
    skip_operations_stage = models.BooleanField(
        default=False,
        help_text="If true, Declaration HOD routes directly to Finance (Operations is skipped).",
    )
    direct_to_finance_from_declaration = models.BooleanField(
        default=False,
        help_text="If true, after Declaration the next lane is Finance.",
    )
    default_workflow_type = models.ForeignKey(
        "clearance.ClearanceWorkflowType", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ClearanceSubFileType(StatusModel):
    """Sub-type within a ClearanceFileType — confirmed as a real, live
    Thosmamis model (`apps.clearance.models.ClearanceSubFileType`), not a
    hypothetical."""

    clearance_file_type = models.ForeignKey(ClearanceFileType, on_delete=models.CASCADE, related_name="sub_types")
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["clearance_file_type", "name"]

    def __str__(self):
        return f"{self.clearance_file_type.name} — {self.name}"
