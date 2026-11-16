"""Read-only mode for workspaces whose subscription is "limited" (trial over
or unpaid past the grace period): members can still sign in, look at and
export their data, and pay -- but nothing new is created or changed until
they do. One checkpoint for every API view, whatever its permissions."""
from django.http import JsonResponse
from django_tenants.utils import get_public_schema_name

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# Still writable while limited: signing in/out and own account, paying,
# and marking notifications read.
ALLOWED_PREFIXES = ("/api/v1/auth/", "/api/v1/billing/", "/api/v1/notifications/")
MESSAGE = ("Your workspace is in read-only mode because the subscription is unpaid. "
           "Pay in Billing to add or change anything again.")


def is_limited(tenant) -> bool:
    if tenant is None or getattr(tenant, "schema_name", None) == get_public_schema_name():
        return False
    from apps.billing.models import Subscription
    status = Subscription.objects.filter(tenant=tenant).values_list("status", flat=True).first()
    return status == "limited"


class LimitedSubscriptionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.method not in SAFE_METHODS and request.path.startswith("/api/")
                and not request.path.startswith(ALLOWED_PREFIXES)
                and is_limited(getattr(request, "tenant", None))):
            return JsonResponse({"detail": MESSAGE, "code": "subscription_limited"}, status=402)
        return self.get_response(request)
