import pytest
from django.conf import settings
from django.urls import reverse
from django_tenants.utils import get_public_schema_name
from rest_framework.test import APIClient

from apps.accounts.models import OTPCode, User
from apps.billing.models import Plan
from apps.core.utils.crypto import hash_token
from apps.tenants.models import Domain, Tenant
from apps.tenants.tasks import provision_tenant_schema

APEX = {"HTTP_HOST": settings.BASE_DOMAIN}


@pytest.fixture
def starter_plan(db):
    return Plan.objects.create(code="starter", name="Starter", monthly_price=0)


@pytest.fixture
def public_tenant(db):
    tenant, _ = Tenant.objects.get_or_create(
        schema_name=get_public_schema_name(),
        defaults={"name": "Public", "plan": "enterprise", "schema_status": "ready"},
    )
    Domain.objects.get_or_create(
        domain=settings.BASE_DOMAIN,
        defaults={"tenant": tenant, "is_primary": True},
    )
    return tenant


@pytest.mark.django_db
def test_register_returns_onboarding_token_fast(starter_plan, public_tenant):
    client = APIClient()
    resp = client.post(
        reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public"),
        {
            "admin_full_name": "Jane Doe",
            "admin_email": "jane@example.com",
            "admin_password": "securepass123",
        },
        format="json",
        **APEX,
    )
    assert resp.status_code == 201
    assert "onboarding_token" in resp.data
    assert "handoff_code" not in resp.data
    assert resp.data["onboarding_step"] == "phone_verification"
    assert resp.data["workspace_status"] == "pending"
    tenant = Tenant.objects.get(pk=resp.data["tenant"]["id"])
    assert tenant.schema_status == "pending"


@pytest.mark.django_db
def test_provision_tenant_schema_task_marks_ready(starter_plan):
    tenant = Tenant.objects.create(name="Task Co", schema_name="task_co_test", schema_status="pending")
    provision_tenant_schema(str(tenant.id))
    tenant.refresh_from_db()
    assert tenant.schema_status == "ready"


@pytest.mark.django_db
def test_otp_verify_requires_onboarding_token(starter_plan, public_tenant):
    from datetime import timedelta
    from django.utils import timezone

    client = APIClient()
    reg = client.post(
        reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public"),
        {"admin_full_name": "John Smith", "admin_email": "john@example.com", "admin_password": "securepass123"},
        format="json",
        **APEX,
    )
    token = reg.data["onboarding_token"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    OTPCode.objects.create(
        phone="+255712345678",
        code_hash=hash_token("123456"),
        expires_at=timezone.now() + timedelta(minutes=5),
    )

    verify = client.post(
        reverse("accounts_public:otp_verify", urlconf="freightbase.urls_public"),
        {"phone": "+255712345678", "code": "123456"},
        format="json",
        **APEX,
    )
    assert verify.status_code == 200
    user = User.objects.get(email="john@example.com")
    assert user.phone_verified_at is not None


@pytest.mark.django_db
def test_onboarding_complete_requires_phone_verified(starter_plan, public_tenant):
    client = APIClient()
    reg = client.post(
        reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public"),
        {"admin_full_name": "Sam Ok", "admin_email": "sam@example.com", "admin_password": "securepass123"},
        format="json",
        **APEX,
    )
    token = reg.data["onboarding_token"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    blocked = client.post(
        reverse("accounts_public:onboarding_complete", urlconf="freightbase.urls_public"),
        **APEX,
    )
    assert blocked.status_code == 400


def _register_and_get_token(client, *, email, name="Test User"):
    resp = client.post(
        reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public"),
        {"admin_full_name": name, "admin_email": email, "admin_password": "securepass123"},
        format="json",
        **APEX,
    )
    assert resp.status_code == 201
    return resp.data["onboarding_token"]


def _verify_phone(client, phone="+255712345678", code="123456"):
    from datetime import timedelta
    from django.utils import timezone

    OTPCode.objects.create(
        phone=phone,
        code_hash=hash_token(code),
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    return client.post(
        reverse("accounts_public:otp_verify", urlconf="freightbase.urls_public"),
        {"phone": phone, "code": code},
        format="json",
        **APEX,
    )


@pytest.mark.django_db
def test_verified_phone_cannot_be_used_by_second_account(starter_plan, public_tenant):
    client_a = APIClient()
    token_a = _register_and_get_token(client_a, email="first@example.com", name="First User")
    client_a.credentials(HTTP_AUTHORIZATION=f"Bearer {token_a}")
    assert _verify_phone(client_a).status_code == 200

    client_b = APIClient()
    token_b = _register_and_get_token(client_b, email="second@example.com", name="Second User")
    client_b.credentials(HTTP_AUTHORIZATION=f"Bearer {token_b}")

    request_otp = client_b.post(
        reverse("accounts_public:otp_request", urlconf="freightbase.urls_public"),
        {"phone": "+255712345678"},
        format="json",
        **APEX,
    )
    assert request_otp.status_code == 400
    assert "already linked" in str(request_otp.data)

    verify = _verify_phone(client_b)
    assert verify.status_code == 400
    assert "already linked" in str(verify.data)


@pytest.mark.django_db
def test_workspace_subdomain_change_returns_handoff(starter_plan):
    from apps.accounts.models import LoginHandoff, Membership
    from apps.accounts.services.workspace import apply_workspace_update

    tenant = Tenant.objects.create(name="Thosma Logistics Ltd", schema_name="thosma_ws_test", schema_status="ready")
    Domain.objects.create(domain=f"munikoabc12345.{settings.BASE_DOMAIN}", tenant=tenant, is_primary=True)
    user = User.objects.create_user(username="thosmaowner", email="owner@thosma.test", password="securepass123")
    Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")

    payload = apply_workspace_update(tenant, {"subdomain": "thosma-logistics", "company_name": "Thosma Logistics Ltd"}, user=user)

    assert payload["subdomain"] == "thosma-logistics"
    assert payload["subdomain_changed"] is True
    assert payload["handoff_code"]
    assert tenant.domains.get(is_primary=True).domain == f"thosma-logistics.{settings.BASE_DOMAIN}"
    assert tenant.domains.filter(domain=f"munikoabc12345.{settings.BASE_DOMAIN}", is_primary=False).exists()
    assert LoginHandoff.objects.filter(code=payload["handoff_code"], tenant=tenant, user=user).exists()


@pytest.mark.django_db
def test_workspace_host_found_and_missing(starter_plan, public_tenant):
    from apps.accounts.views.auth import WorkspaceHostView
    from rest_framework.test import APIRequestFactory

    tenant = Tenant.objects.create(name="Thosma Logistics Ltd", schema_name="thosma_host_test", schema_status="ready")
    Domain.objects.create(domain=f"thosma-logistics.{settings.BASE_DOMAIN}", tenant=tenant, is_primary=True)

    factory = APIRequestFactory()
    found = WorkspaceHostView.as_view()(factory.get("/", {"subdomain": "thosma-logistics"}, **APEX))
    assert found.status_code == 200
    assert found.data["found"] is True
    assert found.data["tenant_name"] == "Thosma Logistics Ltd"

    missing = WorkspaceHostView.as_view()(factory.get("/", {"subdomain": "muniko7f2e176e"}, **APEX))
    assert missing.status_code == 200
    assert missing.data["found"] is False


@pytest.mark.django_db
def test_workspace_setup_allowed_while_schema_pending(starter_plan):
    from rest_framework.test import APIRequestFactory, force_authenticate
    from apps.accounts.models import Membership
    from apps.accounts.views.onboarding import WorkspaceSetupView

    tenant = Tenant.objects.create(
        name="My Workspace", schema_name="pending_setup_test", schema_status="pending",
    )
    Domain.objects.create(domain=f"pendingsetup.{settings.BASE_DOMAIN}", tenant=tenant, is_primary=True)
    user = User.objects.create_user(username="pendingowner", email="owner@pending.test", password="securepass123")
    Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")

    req = APIRequestFactory().patch("/", {"company_name": "Acme Logistics"}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = WorkspaceSetupView.as_view()(req)

    assert resp.status_code == 200
    tenant.refresh_from_db()
    assert tenant.name == "Acme Logistics"
    assert tenant.schema_status == "pending"
