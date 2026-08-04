"""Subdomain selection rules — shared by registration and the live checker.

A tenant's subdomain is their identity on the platform
(<subdomain>.<BASE_DOMAIN> for the UI, <subdomain>.api.<...> for the API), so
the rules live in one place: format, reserved labels, and availability against
both existing schemas and domain rows.
"""
import re

from django.conf import settings
from django.utils.text import slugify

# Infrastructure-ish labels that must never become a tenant workspace.
RESERVED = {
    "www", "api", "admin", "app", "mail", "smtp", "imap", "pop", "ftp",
    "static", "media", "public", "status", "docs", "portal", "support",
    "billing", "help", "blog", "cdn", "assets",
}

_VALID = re.compile(r"^[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])?$")


def normalize(value: str) -> str:
    """Best-effort conversion of free text into a candidate subdomain label."""
    return slugify(value or "")[:40].strip("-")


def check(subdomain: str):
    """Validate + availability. Returns (available: bool, reason: str)."""
    from apps.tenants.models import Tenant, Domain

    if not subdomain or len(subdomain) < 3:
        return False, "Use at least 3 characters."
    if not _VALID.match(subdomain):
        return False, "Only lowercase letters, numbers and hyphens (no leading/trailing hyphen)."
    if subdomain in RESERVED:
        return False, "That name is reserved."
    schema = subdomain.replace("-", "_")
    domain = f"{subdomain}.{settings.BASE_DOMAIN}"
    if Tenant.objects.filter(schema_name=schema).exists() or Domain.objects.filter(domain=domain).exists():
        return False, "That workspace name is already taken."
    return True, ""
