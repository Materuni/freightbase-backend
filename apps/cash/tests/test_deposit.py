"""Module 8 / Phase C — container deposit status history and rollover."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.cash.models import ContainerDeposit, ShippingLine
from apps.cash.views import ContainerDepositViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def call(action_name, method, user, tenant, deposit_id, data=None):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = ContainerDepositViewSet.as_view({method: action_name})
    return view(req, pk=str(deposit_id))


def set_status(user, tenant, deposit_id, status, notes=""):
    return call("set_status", "post", user, tenant, deposit_id, {"status": status, "notes": notes})


def refund(user, tenant, deposit_id, notes=""):
    return call("refund", "post", user, tenant, deposit_id, {"notes": notes})


def rollover(user, tenant, deposit_id, clearance_file_id, reason=""):
    return call("rollover", "post", user, tenant, deposit_id, {"clearance_file": str(clearance_file_id), "reason": reason})


def history(user, tenant, deposit_id):
    return call("history", "get", user, tenant, deposit_id)


def make_clearance_file(schema_name_suffix, requested_by=None):
    from apps.directory.models import Client
    from apps.clearance.models import ClearanceFile, ClearanceFileType
    client = Client.objects.create(name="Test Client")
    file_type = ClearanceFileType.objects.create(name="Import")
    return ClearanceFile.objects.create(
        file_number=f"CF-TEST-{schema_name_suffix}", client=client, file_type=file_type,
    )


def make_deposit(shipping_line=None, amount=Decimal("500")):
    line = shipping_line or ShippingLine.objects.create(name="MSC")
    return ContainerDeposit.objects.create(shipping_line=line, amount=amount)


# ── set_status / history ──────────────────────────────────────────────────

def test_set_status_records_history_and_updates_deposit():
    tenant = make_tenant("t_deposit_set_status")
    user = make_user("deposit_set_status_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        assert deposit.deposit_status == "pending"

        resp = set_status(user, tenant, deposit.id, "paid", notes="Wired to shipping line")
        assert resp.status_code == 200
        deposit.refresh_from_db()
        assert deposit.deposit_status == "paid"

        entries = list(deposit.status_history.all())
        assert len(entries) == 1
        assert entries[0].from_status == "pending"
        assert entries[0].to_status == "paid"
        assert entries[0].changed_by_id == user.id
        assert entries[0].notes == "Wired to shipping line"


def test_set_status_rejects_invalid_status():
    tenant = make_tenant("t_deposit_invalid_status")
    user = make_user("deposit_invalid_status_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        resp = set_status(user, tenant, deposit.id, "not_a_real_status")
        assert resp.status_code == 400
        deposit.refresh_from_db()
        assert deposit.deposit_status == "pending"
        assert deposit.status_history.count() == 0


def test_direct_patch_cannot_change_deposit_status():
    """deposit_status is read-only on the serializer — the only way to
    change it (and get a history entry) is set_status/refund/rollover."""
    tenant = make_tenant("t_deposit_direct_patch")
    user = make_user("deposit_direct_patch_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()

        req = APIRequestFactory().patch("/", {"deposit_status": "paid"}, format="json")
        req.tenant = tenant
        force_authenticate(req, user=user)
        view = ContainerDepositViewSet.as_view({"patch": "partial_update"})
        resp = view(req, pk=str(deposit.id))
        assert resp.status_code == 200

        deposit.refresh_from_db()
        assert deposit.deposit_status == "pending"  # unchanged — silently ignored, not applied
        assert deposit.status_history.count() == 0


def test_history_endpoint_returns_full_trail_newest_first():
    tenant = make_tenant("t_deposit_history")
    user = make_user("deposit_history_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        set_status(user, tenant, deposit.id, "paid")
        set_status(user, tenant, deposit.id, "cleared")

        resp = history(user, tenant, deposit.id)
        assert resp.status_code == 200
        statuses = [row["to_status"] for row in resp.data]
        assert statuses == ["cleared", "paid"]  # newest first


# ── refund ─────────────────────────────────────────────────────────────────

def test_refund_sets_refunded_at_and_logs_history():
    tenant = make_tenant("t_deposit_refund")
    user = make_user("deposit_refund_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        set_status(user, tenant, deposit.id, "paid")

        resp = refund(user, tenant, deposit.id, notes="Cleared and refunded by shipping line")
        assert resp.status_code == 200
        deposit.refresh_from_db()
        assert deposit.deposit_status == "refunded"
        assert deposit.refunded_at is not None

        last_entry = deposit.status_history.first()
        assert last_entry.to_status == "refunded"
        assert last_entry.from_status == "paid"


# ── rollover ────────────────────────────────────────────────────────────────

def test_rollover_creates_rollover_record_and_updates_status():
    tenant = make_tenant("t_deposit_rollover")
    user = make_user("deposit_rollover_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        set_status(user, tenant, deposit.id, "paid")
        cf = make_clearance_file("rollover")

        resp = rollover(user, tenant, deposit.id, cf.id, reason="Applied to next shipment")
        assert resp.status_code == 200
        deposit.refresh_from_db()
        assert deposit.deposit_status == "rolled_over"

        rollover_record = deposit.rollovers.get()
        assert rollover_record.clearance_file_id == cf.id
        assert rollover_record.reason == "Applied to next shipment"
        assert rollover_record.created_by_id == user.id

        last_entry = deposit.status_history.first()
        assert last_entry.to_status == "rolled_over"


def test_rollover_requires_clearance_file():
    tenant = make_tenant("t_deposit_rollover_missing_cf")
    user = make_user("deposit_rollover_missing_cf_user", tenant)
    with schema_context(tenant.schema_name):
        deposit = make_deposit()
        req = APIRequestFactory().post("/", {"reason": "no file given"}, format="json")
        req.tenant = tenant
        force_authenticate(req, user=user)
        view = ContainerDepositViewSet.as_view({"post": "rollover"})
        resp = view(req, pk=str(deposit.id))
        assert resp.status_code == 400
        deposit.refresh_from_db()
        assert deposit.deposit_status == "pending"
