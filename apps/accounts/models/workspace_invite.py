import secrets
from datetime import timedelta

from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from .user import User


def _invite_expiry():
    return timezone.now() + timedelta(days=7)


class WorkspaceInviteQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(accepted_at__isnull=True, expires_at__gt=timezone.now())


class WorkspaceInvite(TimeStampedModel):
    """Pending workspace invite for an email that does not yet have a
    Freightbase account. Name and password are collected when the invitee
    accepts — the inviter only supplies email, access, and org assignment.

    Lives in the public schema (like LoginHandoff) so the apex accept page
    can resolve the invite before any tenant schema is selected."""

    code = models.CharField(max_length=64, unique=True, db_index=True)
    email = models.EmailField()
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="workspace_invites")
    invited_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sent_workspace_invites",
    )
    role = models.CharField(max_length=20, default="staff")
    archetype = models.CharField(max_length=20, default="none")
    payload = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField(default=_invite_expiry)
    accepted_at = models.DateTimeField(null=True, blank=True)

    objects = WorkspaceInviteQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "email"]),
        ]

    def __str__(self):
        return f"invite {self.email} -> {self.tenant}"

    @classmethod
    def issue(cls, *, email, tenant, invited_by=None, role="staff", archetype="none", payload=None) -> "WorkspaceInvite":
        return cls.objects.create(
            code=secrets.token_urlsafe(32),
            email=email.strip().lower(),
            tenant=tenant,
            invited_by=invited_by,
            role=role,
            archetype=archetype or "none",
            payload=payload or {},
            expires_at=_invite_expiry(),
        )

    def refresh_token(self, *, invited_by=None, role=None, archetype=None, payload=None) -> "WorkspaceInvite":
        self.code = secrets.token_urlsafe(32)
        self.expires_at = _invite_expiry()
        self.accepted_at = None
        if invited_by is not None:
            self.invited_by = invited_by
        if role is not None:
            self.role = role
        if archetype is not None:
            self.archetype = archetype or "none"
        if payload is not None:
            self.payload = payload
        self.save()
        return self

    @property
    def is_valid(self) -> bool:
        return self.accepted_at is None and timezone.now() < self.expires_at

    def mark_accepted(self):
        self.accepted_at = timezone.now()
        self.save(update_fields=["accepted_at", "updated_at"])
