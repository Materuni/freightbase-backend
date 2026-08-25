from django.conf import settings
from rest_framework_simplejwt.tokens import AccessToken

from apps.tenants.models import Tenant


def split_full_name(full_name: str) -> tuple[str, str]:
    parts = full_name.strip().split(None, 1)
    first = parts[0]
    last = parts[1] if len(parts) > 1 else ""
    return first, last


def issue_onboarding_token(user, tenant: Tenant) -> str:
    token = AccessToken.for_user(user)
    token["onboarding"] = True
    token["tenant_id"] = str(tenant.id)
    token.set_exp(lifetime=settings.ONBOARDING_ACCESS_LIFETIME)
    return str(token)


def get_onboarding_tenant(request):
    token = request.auth
    if not token or not token.get("onboarding"):
        return None
    tenant_id = token.get("tenant_id")
    if not tenant_id:
        return None
    return Tenant.objects.filter(pk=tenant_id).first()
