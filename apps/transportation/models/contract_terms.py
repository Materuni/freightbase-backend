from django.db import models

from apps.core.models import StatusModel


class ContractTermTemplate(StatusModel):
    """A dashboard-editable default contract term, selectable (or
    auto-applied via `is_default`) when creating a trip. Matches
    Thosmamis's live `ContractTermTemplate`."""

    name = models.CharField(max_length=200)
    contract_term = models.TextField()
    is_default = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [models.Index(fields=["is_default"])]

    def __str__(self):
        return self.name


class TripContractTerm(StatusModel):
    """A contract term attached to a specific trip -- either referencing a
    template (with optional override text) or fully custom. Matches
    Thosmamis's live `TripContractTerm`."""

    trip = models.ForeignKey("transportation.Trip", on_delete=models.CASCADE, related_name="contract_terms")
    template = models.ForeignKey(
        ContractTermTemplate, null=True, blank=True, on_delete=models.SET_NULL, related_name="trip_terms",
    )
    contract_term = models.TextField()
    display_order = models.PositiveIntegerField(default=0)
    is_custom = models.BooleanField(default=False)

    class Meta:
        ordering = ["trip", "display_order", "created_at"]
        indexes = [models.Index(fields=["trip"])]

    def __str__(self):
        return f"{self.trip.reference}: {self.contract_term[:50]}"
