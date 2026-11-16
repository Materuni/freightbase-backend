"""Who may do what in the Platform console.

Access needs two things: a console session (a token minted by the console's
own sign-in, carrying scope="console" -- a workspace session can't open the
console) and a platform_role on the user, read fresh from the database on
every request so revoking a role takes effect at once.
"""
from rest_framework.permissions import BasePermission

ROLES = ("founder", "finance", "sales", "support")

# capability -> roles that have it. The founder has everything.
CAPABILITIES = {
    "view_workspaces": {"founder", "finance", "sales", "support"},
    "view_money": {"founder", "finance", "sales"},
    "record_payment": {"founder", "finance"},
    "view_payments": {"founder", "finance"},
    "change_plan": {"founder", "finance", "sales"},
    "extend_trial": {"founder", "sales"},
    "toggle_feature": {"founder", "sales"},
    "suspend": {"founder", "finance"},
    "rebuild_schema": {"founder", "support"},
    "view_activity": {"founder"},
    # Phase 2
    "manage_plans": {"founder"},
    "view_users": {"founder", "support"},
    "manage_users": {"founder", "support"},
    "manage_team": {"founder"},
}


def role_of(user) -> str:
    role = getattr(user, "platform_role", "") or ""
    return role if role in ROLES else ""


def can(user, capability: str) -> bool:
    return role_of(user) in CAPABILITIES.get(capability, set())


def capabilities_for(role: str) -> list[str]:
    return sorted(c for c, roles in CAPABILITIES.items() if role in roles)


class IsConsoleUser(BasePermission):
    """A console session and an active user with a platform role."""

    message = "Sign in to the Platform console."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        token = getattr(request, "auth", None)
        scope = token.get("scope") if token is not None and hasattr(token, "get") else None
        if scope != "console":
            return False
        if not role_of(user):
            return False
        needed = getattr(view, "capability", None)
        if needed:
            self.message = "Your console role can't do this."
            return can(user, needed)
        return True


def requires(capability: str):
    """Per-action check inside a view that serves several capabilities."""
    from rest_framework.exceptions import PermissionDenied

    def check(user):
        if not can(user, capability):
            raise PermissionDenied("Your console role can't do this.")
    return check
