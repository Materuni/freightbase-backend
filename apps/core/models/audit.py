from django.db import models

from apps.core.utils.audit import get_current_user


class AuditedModel(models.Model):
    """Records who created and who last changed a row (Thosmamis
    UserTrackingMixin: user_created / user_updated). Filled from the request's
    user (apps.core.utils.audit); a value set explicitly is kept, so imports and
    services can name someone else. Mix in before the concrete base, e.g.
    `class Thing(AuditedModel, StatusModel)`."""

    created_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, editable=False,
        related_name="%(app_label)s_%(class)s_created",
    )
    updated_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, editable=False,
        related_name="%(app_label)s_%(class)s_updated",
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        user = get_current_user()
        if user is not None:
            if self._state.adding and self.created_by_id is None:
                self.created_by = user
            self.updated_by = user
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "updated_by" not in update_fields:
                kwargs["update_fields"] = [*update_fields, "updated_by"]
        return super().save(*args, **kwargs)
