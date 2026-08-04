from django.contrib.auth.models import AbstractUser
from django.db import models
from apps.core.models import UUIDModel


class User(AbstractUser, UUIDModel):
    """Platform user. Keeps Django's own is_active (auth backend needs it).
    Tenant membership lives on Membership, not here."""
    phone = models.CharField(max_length=20, blank=True)
    is_platform_admin = models.BooleanField(default=False)

    def __str__(self):
        return self.get_username()
