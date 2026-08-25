from rest_framework.permissions import BasePermission


class IsOnboardingSession(BasePermission):
    """Authenticated request carrying an onboarding JWT from registration."""

    message = "A valid onboarding session is required."

    def has_permission(self, request, view):
        token = request.auth
        return bool(request.user and request.user.is_authenticated and token and token.get("onboarding"))
