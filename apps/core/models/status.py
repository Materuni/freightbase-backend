from django.db import models
from django.utils import timezone
from .base import TimeStampedModel


class StatusChoices(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    ARCHIVED = "archived", "Archived"
    DELETED = "deleted", "Deleted"


ACTIVE_STATES = [StatusChoices.ACTIVE]
INTERNAL_STATES = [StatusChoices.DRAFT, StatusChoices.ACTIVE, StatusChoices.SUSPENDED]


class ActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(status=StatusChoices.ACTIVE)


class InternalManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(status__in=INTERNAL_STATES)


class AllObjectsManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset()


class StatusModel(TimeStampedModel):
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.ACTIVE, db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    status_changed_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_status_changes",
    )
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveManager()
    internal = InternalManager()
    all_objects = AllObjectsManager()

    @property
    def is_active(self) -> bool:
        return self.status == StatusChoices.ACTIVE

    def _set_status(self, new_status, changed_by=None, extra_fields=None):
        self.status = new_status
        self.status_changed_at = timezone.now()
        self.status_changed_by = changed_by
        fields = ["status", "status_changed_at", "status_changed_by"] + (extra_fields or [])
        self.save(update_fields=fields)

    def soft_delete(self, changed_by=None):
        self.deleted_at = timezone.now()
        self._set_status(StatusChoices.DELETED, changed_by, extra_fields=["deleted_at"])

    def suspend(self, changed_by=None, extra_fields=None):
        self._set_status(StatusChoices.SUSPENDED, changed_by, extra_fields=extra_fields)

    def activate(self, changed_by=None):
        self._set_status(StatusChoices.ACTIVE, changed_by)

    def archive(self, changed_by=None):
        self._set_status(StatusChoices.ARCHIVED, changed_by)

    class Meta:
        abstract = True
