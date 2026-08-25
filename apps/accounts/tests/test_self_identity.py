"""Module 1 / Phase A follow-up (frontend Phase A re-verification, 2026-08-11).

The self-identity endpoints a frontend permission hook would call after
login (LoginView), after a workspace-switch handoff (HandoffLoginView), and
on session-restore (MeView) did not return `archetype`, only `role` — even
though it's been on `Membership` since Phase A and the full team list
(`MemberSerializer`) already exposes it per-row. A frontend can't build
`isHeadOfFinance` etc. off the one endpoint it's supposed to use for
self-lookup without this. Covers all three response shapes.
"""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import LoginHandoff, Membership, User
from apps.accounts.serializers import LoginSerializer
from apps.accounts.views.auth import HandoffLoginView, MeView
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, password="orig-pw-12345"):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password=password)


def make_membership(user, tenant, *, role="staff", archetype="none", status="active"):
    return Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status=status)


def test_me_view_returns_archetype_for_active_member():
    tenant = make_tenant("t_self_me")
    user = make_user("me_user")
    make_membership(user, tenant, role="owner", archetype="finance")

    req = APIRequestFactory().get("/")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["role"] == "owner"
    assert resp.data["archetype"] == "finance"
    assert resp.data["schema_status"] == "ready"


def test_me_view_returns_profile_fields():
    tenant = make_tenant("t_self_me_profile")
    user = make_user("profile_user")
    user.first_name = "Jane"
    user.last_name = "Doe"
    user.phone = "+255700000000"
    user.save(update_fields=["first_name", "last_name", "phone"])
    make_membership(user, tenant, role="staff", archetype="hod")

    req = APIRequestFactory().get("/")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["first_name"] == "Jane"
    assert resp.data["last_name"] == "Doe"
    assert resp.data["phone"] == "+255700000000"
    assert resp.data["display_name"] == "Jane Doe"
    assert resp.data["archetype"] == "hod"


def test_me_view_patch_updates_profile():
    tenant = make_tenant("t_self_me_patch")
    user = make_user("patch_user")
    make_membership(user, tenant)

    req = APIRequestFactory().patch("/", {"first_name": "Sam", "last_name": "Okello", "phone": "0712345678"}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["display_name"] == "Sam Okello"
    user.refresh_from_db()
    assert user.first_name == "Sam"
    assert user.last_name == "Okello"
    assert user.phone == "0712345678"


def test_me_view_archetype_none_when_no_active_membership():
    tenant = make_tenant("t_self_me_none")
    user = make_user("me_user_none")
    # No membership at all in this tenant.

    req = APIRequestFactory().get("/")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["role"] is None
    assert resp.data["archetype"] is None
    assert resp.data["schema_status"] == "ready"


def test_me_view_pending_skips_tenant_schema_lookups():
    tenant = Tenant.objects.create(
        schema_name="t_self_me_pending", name="Pending Workspace", schema_status="pending",
    )
    user = make_user("me_pending")
    make_membership(user, tenant, role="owner")

    req = APIRequestFactory().get("/")
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["schema_status"] == "pending"
    assert resp.data["job_category_id"] is None
    assert resp.data["job_category_name"] is None


def test_me_view_schema_status_null_without_tenant():
    user = make_user("me_no_tenant")
    req = APIRequestFactory().get("/")
    req.tenant = None
    force_authenticate(req, user=user)
    resp = MeView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["schema_status"] is None


def test_login_serializer_returns_archetype():
    tenant = make_tenant("t_self_login")
    user = make_user("login_user")
    make_membership(user, tenant, role="admin", archetype="hod")

    req = APIRequestFactory().post("/")
    req.tenant = tenant
    s = LoginSerializer(data={"email": "login_user@example.com", "password": "orig-pw-12345"}, context={"request": req})
    with schema_context(tenant.schema_name):
        assert s.is_valid(), s.errors
        data = s.validated_data

    assert data["role"] == "admin"
    assert data["archetype"] == "hod"


def test_handoff_login_view_returns_archetype():
    tenant = make_tenant("t_self_handoff")
    user = make_user("handoff_user")
    make_membership(user, tenant, role="staff", archetype="finance")
    handoff = LoginHandoff.issue(user, tenant)

    req = APIRequestFactory().post("/", {"code": handoff.code}, format="json")
    req.tenant = tenant
    resp = HandoffLoginView.as_view()(req)

    assert resp.status_code == 200
    assert resp.data["role"] == "staff"
    assert resp.data["archetype"] == "finance"
