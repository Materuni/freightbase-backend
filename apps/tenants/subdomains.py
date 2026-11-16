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
    "console",  # the Platform console (console.<domain>)
}

_VALID = re.compile(r"^[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])?$")
_SUFFIX_WORDS = {"ltd", "limited", "co", "company", "inc", "llc", "plc", "tz"}


def normalize(value: str) -> str:
    """Best-effort conversion of free text into a candidate subdomain label."""
    return slugify(value or "")[:40].strip("-")


def _significant_words(company_name: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9]+", company_name or "")
    return [w for w in words if w.lower() not in _SUFFIX_WORDS]


def _initials_subdomain(words: list[str]) -> str:
    if not words:
        return ""
    label = "".join(word[0].lower() for word in words if word)
    return label[:40]


def _compact_subdomain(words: list[str]) -> str:
    compact = "".join(word.lower() for word in words if word)
    return compact[:40]


def _candidate_variants(company_name: str) -> list[tuple[str, str]]:
    name = (company_name or "").strip()
    words = _significant_words(name)
    variants: list[tuple[str, str]] = []

    if words:
        full = normalize(" ".join(words))
        if full:
            variants.append(("full", full))

    if len(words) >= 2:
        medium = normalize(" ".join(words[:2]))
        if medium:
            variants.append(("medium", medium))

    if words:
        short = normalize(words[0])
        if short:
            variants.append(("short", short))

    all_words = re.findall(r"[A-Za-z0-9]+", name)
    initials = _initials_subdomain(all_words)
    if len(initials) >= 3:
        variants.append(("initials", initials))

    compact = _compact_subdomain(words)
    if len(compact) >= 3:
        variants.append(("compact", compact))

    bases = [sub for _, sub in variants if sub]
    for base in bases[:3]:
        for suffix in ("co", "tz", "2"):
            variants.append((f"{base.split('-')[0]}-{suffix}", f"{base}-{suffix}"))

    seen: set[str] = set()
    ordered: list[tuple[str, str]] = []
    for label, sub in variants:
        if sub in seen:
            continue
        seen.add(sub)
        ordered.append((label, sub))
    return ordered


def check(subdomain: str, *, exclude_subdomain: str | None = None):
    """Validate + availability. Returns (available: bool, reason: str)."""
    from apps.tenants.models import Tenant, Domain

    if exclude_subdomain and subdomain == exclude_subdomain:
        return True, ""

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


def suggest_from_company_name(
    company_name: str,
    *,
    exclude_subdomain: str | None = None,
    limit: int = 4,
) -> list[dict]:
    """Return up to `limit` available subdomain suggestions for a company name."""
    suggestions: list[dict] = []
    for label, subdomain in _candidate_variants(company_name):
        available, _reason = check(subdomain, exclude_subdomain=exclude_subdomain)
        if not available:
            continue
        suggestions.append({
            "subdomain": subdomain,
            "label": label,
            "preview_domain": f"{subdomain}.{settings.BASE_DOMAIN}",
            "available": True,
        })
        if len(suggestions) >= limit:
            break
    return suggestions
