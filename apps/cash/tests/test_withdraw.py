"""Withdraw (cancel) pending cash requests by their creator."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.cash.models import CashRequest
from apps.cash.views import CashRequestViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_request(*, amount=Decimal("100"), requested_by):
    return CashRequest.objects.create(
        description="Test expense", currency="USD", amount_requested=amount, requested_by=requested_by,
    )


def withdraw(user, tenant, cr_id, data=None):
    req = APIRequestFactory().post("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = CashRequestViewSet.as_view({"post": "withdraw"})
    return view(req, pk=str(cr_id))


def test_creator_can_withdraw_pending_request():
    tenant = make_tenant("t_withdraw_ok")
    creator = make_user("withdraw_creator", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(requested_by=creator)
        resp = withdraw(creator, tenant, cr.id, {"reason": "no longer needed"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.status == "suspended"
        assert cr.approval_notes == "no longer needed"


def test_non_creator_cannot_withdraw():
    tenant = make_tenant("t_withdraw_denied")
    creator = make_user("withdraw_owner", tenant)
    other = make_user("withdraw_other", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(requested_by=creator)
        resp = withdraw(other, tenant, cr.id)
        assert resp.status_code == 403


def test_cannot_withdraw_approved_request():
    tenant = make_tenant("t_withdraw_approved")
    creator = make_user("withdraw_approved_creator", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(requested_by=creator)
        cr.approval_status = "approved"
        cr.amount_approved = cr.amount_requested
        cr.save(update_fields=["approval_status", "amount_approved"])
        resp = withdraw(creator, tenant, cr.id)
        assert resp.status_code == 400
