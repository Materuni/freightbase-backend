from django.db import models
from apps.core.models import StatusModel


class LetterCategory(StatusModel):
    """e.g. 'Extension Request', 'Customs Query', 'General Correspondence'."""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
