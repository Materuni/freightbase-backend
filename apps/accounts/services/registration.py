import re
import uuid

from django.conf import settings
from django.db import transaction

from apps.accounts.models import Membership, User
from apps.accounts.utils import username_from_email
from apps.billing.models import Plan
from apps.billing.services import start_trial
from apps.tenants.models import Domain, Tenant
from apps.tenants.tasks import provision_tenant_schema

DEFAULT_SIGNUP_PLAN_CODE = "starter"


def generate_subdomain_label(seed: str) -> str:
    slug = re.sub(r"[^a-z0-9]", "", seed.lower())[:32] or "workspace"
    return f"{slug}{uuid.uuid4().hex[:8]}"


def register_tenant(
    *,
    company_name: str,
    subdomain_label: str,
    schema_name: str,
    admin_email: str,
    admin_first_name: str,
    admin_last_name: str,
    admin_password: str,
) -> tuple[Tenant, User]:
    plan = Plan.objects.filter(code=DEFAULT_SIGNUP_PLAN_CODE).first()
    if plan is None:
        raise ValueError("Signup is temporarily unavailable. The Starter plan has not been seeded.")

    tenant = Tenant.objects.create(
        name=company_name,
        schema_name=schema_name,
        contact_email=admin_email,
        schema_status="pending",
    )
    domain = f"{subdomain_label}.{settings.BASE_DOMAIN}"
    Domain.objects.create(domain=domain, tenant=tenant, is_primary=True)

    start_trial(tenant, plan)

    with transaction.atomic():
        user = User(
            username=username_from_email(admin_email),
            email=admin_email,
            first_name=admin_first_name,
            last_name=admin_last_name,
        )
        user.set_password(admin_password)
        user.save()
        Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")

    transaction.on_commit(lambda: provision_tenant_schema.delay(tenant.id))
    return tenant, user
