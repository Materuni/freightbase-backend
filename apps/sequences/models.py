from django.db import models

from apps.core.models import TimeStampedModel


class NumberSequence(TimeStampedModel):
    """The last number handed out for one kind of document in one year.

    One row per (key, year), in the tenant's own schema, so every company
    counts its own files, trips and invoices. The row is what gets locked
    while a number is taken — see apps.sequences.services.next_number.
    """

    key = models.CharField(max_length=50)
    year = models.PositiveSmallIntegerField()
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["key", "-year"]
        constraints = [
            models.UniqueConstraint(fields=["key", "year"], name="sequences_one_row_per_key_year"),
        ]

    def __str__(self):
        return f"{self.key} {self.year}: {self.last_value}"
