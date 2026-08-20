"""Module 8 / Phase A — multi-level cash-request approval.

Covers RULES.md §5's requirements for this phase: configured-threshold/role
enforcement, the single-level regression guard, and the mid-flight
reconfiguration snapshot (design.md §5's edge case).

apps.cash is tenant-scoped, so every CashRequest/CashSystemConfiguration
operation (including the view calls, which query those models) must run
inside `schema_context(tenant.schema_name)` — Membership/User/Tenant are
shared-schema and can be created outside it.
"""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.cash.models import CashRequest, CashSystemConfiguration
from apps.cash.views import CashRequestViewSet, CashSystemConfigurationView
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


def call_action(method_map, user, tenant, cr_id=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = CashRequestViewSet.as_view(method_map)
    return view(req, pk=str(cr_id)) if cr_id is not None else view(req)


def call_config(http_method, user, tenant, data=None):
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return CashSystemConfigurationView.as_view()(req)


def approve(user, tenant, cr_id, data=None):
    return call_action({"post": "approve"}, user, tenant, cr_id, data)


def reject(user, tenant, cr_id, data=None):
    return call_action({"post": "reject"}, user, tenant, cr_id, data)


def by_approver(user, tenant):
    return call_action({"get": "by_approver"}, user, tenant)


def two_level_config(threshold=Decimal("100")):
    """Caller must already be inside the tenant's schema_context."""
    return CashSystemConfiguration.objects.create(
        approval_levels=2, first_level_approver_role="hod", first_level_max_amount=threshold,
        second_level_approver_role="finance",
    )


# ── Single-level (regression guard — default config) ─────────────────────

def test_single_level_default_config_hod_approves_directly():
    tenant = make_tenant("t_single_level")
    hod = make_user("single_level_hod", tenant, archetype="hod")
    requester = make_user("single_level_requester", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(amount=Decimal("50"), requested_by=requester)
        assert cr.required_approval_levels == 1

        resp = approve(hod, tenant, cr.id, {"amount_approved": "50"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"
        assert cr.amount_approved == Decimal("50")
        assert cr.approvals.count() == 1


def test_single_level_finance_staff_cannot_approve_hod_level():
    """Default config's level-1 role is 'hod' — a finance-archetype user
    isn't automatically eligible just because they can approve some other
    tenant's differently-configured level 1."""
    tenant = make_tenant("t_single_level_denied")
    finance = make_user("single_level_finance_denied", tenant, archetype="finance")
    requester = make_user("single_level_requester_denied", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(requested_by=requester)

        resp = approve(finance, tenant, cr.id)
        assert resp.status_code == 403
        cr.refresh_from_db()
        assert cr.approval_status == "pending"


# ── Two-level ──────────────────────────────────────────────────────────────

def test_two_level_requires_both_levels_in_order():
    tenant = make_tenant("t_two_level")
    hod = make_user("two_level_hod", tenant, archetype="hod")
    finance = make_user("two_level_finance", tenant, archetype="finance")
    requester = make_user("two_level_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config()
        cr = make_request(amount=Decimal("500"), requested_by=requester)  # over threshold -> needs level 2
        assert cr.required_approval_levels == 2

        resp1 = approve(hod, tenant, cr.id)
        assert resp1.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "pending"  # still needs level 2
        assert cr.amount_approved == Decimal("0")

        resp2 = approve(finance, tenant, cr.id, {"amount_approved": "500"})
        assert resp2.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"
        assert cr.amount_approved == Decimal("500")
        assert list(cr.approvals.values_list("level", flat=True)) == [1, 2]


def test_two_level_finance_cannot_approve_level_1():
    tenant = make_tenant("t_two_level_wrong_role")
    finance = make_user("two_level_wrong_role_finance", tenant, archetype="finance")
    requester = make_user("two_level_wrong_role_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config()
        cr = make_request(amount=Decimal("500"), requested_by=requester)

        resp = approve(finance, tenant, cr.id)
        assert resp.status_code == 403
        cr.refresh_from_db()
        assert cr.approval_status == "pending"
        assert cr.approvals.count() == 0


def test_two_level_reject_at_level_1_halts_chain():
    tenant = make_tenant("t_two_level_reject")
    hod = make_user("two_level_reject_hod", tenant, archetype="hod")
    finance = make_user("two_level_reject_finance", tenant, archetype="finance")
    requester = make_user("two_level_reject_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config()
        cr = make_request(amount=Decimal("500"), requested_by=requester)

        resp = reject(hod, tenant, cr.id, {"notes": "budget exceeded"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "rejected"

        # Level 2 can no longer act — the chain is over.
        resp2 = approve(finance, tenant, cr.id)
        assert resp2.status_code == 400


def test_low_amount_under_two_level_config_only_needs_level_1():
    tenant = make_tenant("t_two_level_low_amount")
    hod = make_user("two_level_low_amount_hod", tenant, archetype="hod")
    requester = make_user("two_level_low_amount_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config(threshold=Decimal("1000"))
        cr = make_request(amount=Decimal("50"), requested_by=requester)  # under threshold
        assert cr.required_approval_levels == 1

        resp = approve(hod, tenant, cr.id, {"amount_approved": "50"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"


def test_owner_can_approve_at_any_level():
    tenant = make_tenant("t_owner_any_level")
    owner = make_user("owner_any_level", tenant, role="owner")
    requester = make_user("owner_any_level_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config()
        cr = make_request(amount=Decimal("500"), requested_by=requester)

        assert approve(owner, tenant, cr.id).status_code == 200
        assert approve(owner, tenant, cr.id, {"amount_approved": "500"}).status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"


# ── Mid-flight reconfiguration doesn't affect in-flight requests ─────────

def test_reconfiguration_mid_flight_does_not_change_in_flight_request():
    tenant = make_tenant("t_reconfig")
    hod = make_user("reconfig_hod", tenant, archetype="hod")
    finance = make_user("reconfig_finance", tenant, archetype="finance")
    requester = make_user("reconfig_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config(threshold=Decimal("100"))

        cr = make_request(amount=Decimal("500"), requested_by=requester)
        assert cr.required_approval_levels == 2

        # Tenant reconfigures to single-level after the request was created.
        config = CashSystemConfiguration.objects.get()
        config.approval_levels = 1
        config.save()

        # The in-flight request must still require both levels — its
        # snapshot, not the live config, governs.
        resp1 = approve(hod, tenant, cr.id)
        assert resp1.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "pending"  # still needs level 2, unaffected by the reconfig

        resp2 = approve(finance, tenant, cr.id, {"amount_approved": "500"})
        assert resp2.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"

        # A brand-new request, created after the reconfig, follows the new rule.
        new_cr = make_request(amount=Decimal("500"), requested_by=requester)
        assert new_cr.required_approval_levels == 1


# ── Payment gated on full approval ────────────────────────────────────────

def test_payment_unreachable_until_all_levels_cleared():
    tenant = make_tenant("t_payment_gated")
    hod = make_user("payment_gated_hod", tenant, archetype="hod")
    finance_user = make_user("payment_gated_finance", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        from apps.branches.models import Branch, BranchAuthorization
        two_level_config()
        branch = Branch.objects.create(name="HQ", branch_code="GATE1", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance_user)
        cr = make_request(amount=Decimal("500"), requested_by=finance_user)

        assert approve(hod, tenant, cr.id).status_code == 200  # level 1 only
        cr.refresh_from_db()
        assert cr.approval_status == "pending"

        with pytest.raises(ValueError, match="not approved for payment"):
            cr.process_payment(processed_by=finance_user, branch=branch, payment_method="cash")


# ── by-approver queue ──────────────────────────────────────────────────────

def test_by_approver_queue_shows_only_eligible_requests():
    tenant = make_tenant("t_by_approver")
    hod = make_user("by_approver_hod", tenant, archetype="hod")
    finance_user = make_user("by_approver_finance", tenant, archetype="finance")
    staff = make_user("by_approver_staff", tenant)
    requester = make_user("by_approver_requester", tenant)
    with schema_context(tenant.schema_name):
        two_level_config()
        low = make_request(amount=Decimal("50"), requested_by=requester)    # level 1 only, hod-eligible
        high = make_request(amount=Decimal("500"), requested_by=requester)  # level 1 first (hod), then level 2

        hod_queue = by_approver(hod, tenant).data
        assert {r["id"] for r in hod_queue} == {str(low.id), str(high.id)}

        finance_queue = by_approver(finance_user, tenant).data
        assert finance_queue == []  # neither request is at level 2 yet

        staff_queue = by_approver(staff, tenant).data
        assert staff_queue == []


# ── Config view permissions ────────────────────────────────────────────────

def test_config_view_get_allowed_for_any_tenant_member_patch_restricted():
    tenant = make_tenant("t_config_view")
    staff = make_user("config_view_staff", tenant)
    owner = make_user("config_view_owner", tenant, role="owner")
    with schema_context(tenant.schema_name):
        get_resp = call_config("get", staff, tenant)
        assert get_resp.status_code == 200

        denied = call_config("patch", staff, tenant, data={"approval_levels": 2})
        assert denied.status_code == 403

        allowed = call_config("patch", owner, tenant, data={"approval_levels": 2})
        assert allowed.status_code == 200
        assert CashSystemConfiguration.objects.get().approval_levels == 2


def test_reject_after_full_approval_before_payment():
    tenant = make_tenant("t_reject_after_approve")
    hod = make_user("reject_after_hod", tenant, archetype="hod")
    requester = make_user("reject_after_req", tenant)
    with schema_context(tenant.schema_name):
        cr = make_request(requested_by=requester)
        assert approve(hod, tenant, cr.id, {"amount_approved": "100"}).status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"

        resp = reject(hod, tenant, cr.id, {"notes": "no longer needed"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "rejected"
        assert cr.amount_approved == 0


def test_reject_after_payment_is_blocked():
    from apps.branches.models import Branch, BranchAuthorization

    tenant = make_tenant("t_reject_after_pay")
    finance = make_user("reject_after_pay_fin", tenant, archetype="finance")
    hod = make_user("reject_after_pay_hod", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="RAP1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_request(requested_by=finance)
        cr.approve(hod, amount=Decimal("50"))
        cr.process_payment(processed_by=finance, branch=branch, payment_method="cash")

        resp = reject(hod, tenant, cr.id, {"notes": "too late"})
        assert resp.status_code == 400
        cr.refresh_from_db()
        assert cr.approval_status == "approved"


def test_hod_cannot_reject_after_finance_is_the_last_approver():
    """Two-level Thosmamis shape: operations HODs approve first; only Head
    of Finance (last level) may un-approve before payment."""
    tenant = make_tenant("t_reject_last_level")
    hod = make_user("reject_last_hod", tenant, archetype="hod")
    finance = make_user("reject_last_fin", tenant, archetype="finance")
    requester = make_user("reject_last_req", tenant)
    with schema_context(tenant.schema_name):
        two_level_config(threshold=Decimal("10"))
        cr = make_request(amount=Decimal("100"), requested_by=requester)
        assert approve(hod, tenant, cr.id, {"amount_approved": "100"}).status_code == 200
        assert approve(finance, tenant, cr.id, {"amount_approved": "100"}).status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "approved"

        denied = reject(hod, tenant, cr.id, {"notes": "ops changed mind"})
        assert denied.status_code == 403
        cr.refresh_from_db()
        assert cr.approval_status == "approved"

        allowed = reject(finance, tenant, cr.id, {"notes": "no longer needed"})
        assert allowed.status_code == 200
        cr.refresh_from_db()
        assert cr.approval_status == "rejected"


def test_config_head_of_finance_can_pay_round_trip():
    tenant = make_tenant("t_config_payers")
    owner = make_user("config_payers_owner", tenant, role="owner")
    with schema_context(tenant.schema_name):
        resp = call_config("patch", owner, tenant, data={
            "approval_levels": 2,
            "first_level_approver_role": "hod",
            "second_level_approver_role": "finance",
            "head_of_finance_can_pay": False,
        })
        assert resp.status_code == 200
        assert resp.data["head_of_finance_can_pay"] is False
        assert CashSystemConfiguration.objects.get().head_of_finance_can_pay is False
