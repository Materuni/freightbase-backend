from django.db import models

from apps.core.models import StatusModel


class Destination(StatusModel):
    """A canonical destination for trips, enabling clean aggregation and
    reporting instead of free-text destination strings. Matches
    Thosmamis's live `Destination`. Trip.destination stays a free-text
    field (unchanged) -- this catalog is additive, matching the flat
    file's own tenant-configuration note that this piece was still
    undecided; not enforced as a required FK on Trip this phase."""

    name = models.CharField(max_length=200, unique=True)
    country = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
