import secrets
from datetime import timedelta
from django.db import models
from django.utils import timezone
from apps.core.models import TimeStampedModel
from .user import User


def _default_expiry():
    return timezone.now() + timedelta(minutes=15)


class LoginHandoff(TimeStampedModel):
    """A short-lived, single-use code minted during apex sign-in so a user
    typing credentials on the apex (no tenant context) can complete sign-in,
    already authenticated, on their tenant's own subdomain. Browser storage is
    per-origin, so the apex cannot simply "log the user in" on a different host
    — it hands off a code the tenant origin exchanges for a real session."""

    code = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="login_handoffs")
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="login_handoffs")
    expires_at = models.DateTimeField(default=_default_expiry)

    @classmethod
    def issue(cls, user, tenant) -> "LoginHandoff":
        return cls.objects.create(user=user, tenant=tenant, code=secrets.token_urlsafe(32))

    @property
    def is_valid(self) -> bool:
        return timezone.now() < self.expires_at

    def __str__(self):
        return f"handoff for {self.user} -> {self.tenant}"
