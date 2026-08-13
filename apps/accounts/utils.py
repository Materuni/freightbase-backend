import re

from apps.accounts.models import User


def username_from_email(email: str) -> str:
    """Derive a unique internal Django username from an email address.

    Users never see or type this — email is the login identifier."""
    base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0].lower())[:140] or "user"
    candidate, i = base, 1
    while User.objects.filter(username=candidate).exists():
        candidate = f"{base}{i}"
        i += 1
    return candidate
