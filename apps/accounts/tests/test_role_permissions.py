"""Module 1 / Phase A — role-permission layer.

Covers the tenant-scoped User helper methods (is_md/is_hod/is_finance/
is_head_of_finance) and the DRF permission classes built on top of them
(IsOwnerOrHOD, IsFinance, IsHeadOfFinance), including the negative and
cross-tenant-isolation cases required by RULES.md §5.
"""
import pytest
from django.contrib.auth.models import AnonymousUser
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User, Membership
from apps.core.permissions import IsOwnerOrHOD, IsFinance, IsHeadOfFinance
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password="x")


def make_membership(user, tenant, role="staff", archetype="none", status="active"):
    return Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status=status)


def request_for(user, tenant):
    req = APIRequestFactory().get("/")
    req.user = user
    req.tenant = tenant
    return req


# ── User helper methods ──────────────────────────────────────────────────

def test_is_md_true_for_owner_role():
    tenant = make_tenant("t_ismd")
    user = make_user("owner_ismd")
    make_membership(user, tenant, role="owner")
    assert user.is_md(tenant) is True


def test_is_md_false_for_admin_role():
    tenant = make_tenant("t_ismd_admin")
    user = make_user("admin_ismd")
    make_membership(user, tenant, role="admin")
    assert user.is_md(tenant) is False


def test_is_hod_true_for_hod_archetype():
    tenant = make_tenant("t_ishod")
    user = make_user("hod_user")
    make_membership(user, tenant, role="staff", archetype="hod")
    assert user.is_hod(tenant) is True


def test_is_hod_false_without_archetype():
    tenant = make_tenant("t_ishod_neg")
    user = make_user("staff_user")
    make_membership(user, tenant, role="staff", archetype="none")
    assert user.is_hod(tenant) is False


def test_is_finance_and_is_head_of_finance_true_for_finance_archetype():
    tenant = make_tenant("t_isfin")
    user = make_user("finance_user")
    make_membership(user, tenant, role="staff", archetype="finance")
    assert user.is_finance(tenant) is True
    assert user.is_head_of_finance(tenant) is True


def test_cashier_is_finance_but_not_head_of_finance():
    tenant = make_tenant("t_cashier")
    user = make_user("cashier_user")
    make_membership(user, tenant, role="staff", archetype="cashier")
    assert user.is_finance(tenant) is True
    assert user.is_head_of_finance(tenant) is False


def test_is_head_of_finance_false_for_hod_archetype_alone():
    """A department head who isn't the finance archetype must not be able to
    approve branch transactions — Thosmamis's is_head_of_finance() requires
    HOD *of Finance specifically*, not HOD of any department."""
    tenant = make_tenant("t_hod_not_fin")
    user = make_user("hod_not_finance")
    make_membership(user, tenant, role="staff", archetype="hod")
    assert user.is_head_of_finance(tenant) is False


def test_owner_role_alone_does_not_grant_head_of_finance():
    """design.md §4: Owner/Admin do NOT get approval authority for free —
    the rule is not weakened by workspace role."""
    tenant = make_tenant("t_owner_not_fin")
    user = make_user("owner_not_finance")
    make_membership(user, tenant, role="owner", archetype="none")
    assert user.is_head_of_finance(tenant) is False


def test_no_membership_denies_everything():
    tenant = make_tenant("t_no_membership")
    user = make_user("stranger")
    assert user.is_md(tenant) is False
    assert user.is_hod(tenant) is False
    assert user.is_finance(tenant) is False
    assert user.is_head_of_finance(tenant) is False


def test_suspended_membership_denies_everything():
    tenant = make_tenant("t_suspended")
    user = make_user("suspended_owner")
    make_membership(user, tenant, role="owner", archetype="finance", status="suspended")
    assert user.is_md(tenant) is False
    assert user.is_head_of_finance(tenant) is False


def test_role_and_archetype_are_scoped_per_tenant_not_globally():
    """The same person can be HOD at one tenant and a nobody at another —
    a global 'is this user an HOD anywhere' check would leak across tenants."""
    tenant_a = make_tenant("t_cross_a")
    tenant_b = make_tenant("t_cross_b")
    user = make_user("multi_tenant_user")
    make_membership(user, tenant_a, role="owner", archetype="hod")
    # No membership at all on tenant_b.
    assert user.is_md(tenant_a) is True
    assert user.is_hod(tenant_a) is True
    assert user.is_md(tenant_b) is False
    assert user.is_hod(tenant_b) is False


# ── DRF permission classes ───────────────────────────────────────────────

def test_is_owner_or_hod_allows_owner_admin_and_hod_archetype():
    tenant = make_tenant("t_perm_owner_hod")
    owner = make_user("perm_owner")
    admin = make_user("perm_admin")
    hod = make_user("perm_hod")
    make_membership(owner, tenant, role="owner")
    make_membership(admin, tenant, role="admin")
    make_membership(hod, tenant, role="staff", archetype="hod")

    perm = IsOwnerOrHOD()
    assert perm.has_permission(request_for(owner, tenant), None) is True
    assert perm.has_permission(request_for(admin, tenant), None) is True
    assert perm.has_permission(request_for(hod, tenant), None) is True


def test_is_owner_or_hod_denies_staff_and_viewer():
    tenant = make_tenant("t_perm_owner_hod_neg")
    staff = make_user("perm_staff")
    viewer = make_user("perm_viewer")
    make_membership(staff, tenant, role="staff")
    make_membership(viewer, tenant, role="viewer")

    perm = IsOwnerOrHOD()
    assert perm.has_permission(request_for(staff, tenant), None) is False
    assert perm.has_permission(request_for(viewer, tenant), None) is False


def test_is_finance_allows_finance_and_cashier_archetypes():
    tenant = make_tenant("t_perm_finance")
    finance_user = make_user("perm_finance")
    cashier_user = make_user("perm_cashier")
    hod_user = make_user("perm_finance_hod")
    make_membership(finance_user, tenant, role="staff", archetype="finance")
    make_membership(cashier_user, tenant, role="staff", archetype="cashier")
    make_membership(hod_user, tenant, role="staff", archetype="hod")

    perm = IsFinance()
    assert perm.has_permission(request_for(finance_user, tenant), None) is True
    assert perm.has_permission(request_for(cashier_user, tenant), None) is True
    assert perm.has_permission(request_for(hod_user, tenant), None) is False


def test_is_head_of_finance_denies_owner_and_admin_without_archetype():
    """Negative case for the approval gate specifically: Owner/Admin without
    the finance archetype must be rejected, matching Thosmamis's
    BranchTransactionApprovalView (only is_head_of_finance() may approve)."""
    tenant = make_tenant("t_perm_hof_neg")
    owner = make_user("perm_hof_owner")
    admin = make_user("perm_hof_admin")
    make_membership(owner, tenant, role="owner")
    make_membership(admin, tenant, role="admin")

    perm = IsHeadOfFinance()
    assert perm.has_permission(request_for(owner, tenant), None) is False
    assert perm.has_permission(request_for(admin, tenant), None) is False


def test_is_head_of_finance_allows_finance_archetype():
    tenant = make_tenant("t_perm_hof_pos")
    user = make_user("perm_hof_finance")
    make_membership(user, tenant, role="staff", archetype="finance")

    assert IsHeadOfFinance().has_permission(request_for(user, tenant), None) is True


def test_is_head_of_finance_denies_cashier():
    tenant = make_tenant("t_perm_hof_cashier")
    user = make_user("perm_hof_cashier")
    make_membership(user, tenant, role="staff", archetype="cashier")

    assert IsHeadOfFinance().has_permission(request_for(user, tenant), None) is False


def test_permission_classes_deny_when_membership_belongs_to_other_tenant():
    """Cross-tenant isolation for the permission classes themselves, not just
    the model methods: a valid owner/finance membership at tenant A must not
    authorize an action against tenant B."""
    tenant_a = make_tenant("t_perm_cross_a")
    tenant_b = make_tenant("t_perm_cross_b")
    user = make_user("perm_cross_user")
    make_membership(user, tenant_a, role="owner", archetype="finance")

    assert IsOwnerOrHOD().has_permission(request_for(user, tenant_b), None) is False
    assert IsFinance().has_permission(request_for(user, tenant_b), None) is False
    assert IsHeadOfFinance().has_permission(request_for(user, tenant_b), None) is False


def test_permission_classes_deny_unauthenticated_and_missing_tenant():
    tenant = make_tenant("t_perm_unauth")
    user = make_user("perm_unauth_user")
    make_membership(user, tenant, role="owner", archetype="finance")

    req = APIRequestFactory().get("/")
    req.user = AnonymousUser()
    req.tenant = tenant
    assert IsOwnerOrHOD().has_permission(req, None) is False

    req2 = request_for(user, None)
    assert IsHeadOfFinance().has_permission(req2, None) is False


def test_platform_admin_bypasses_tenant_role_checks():
    tenant = make_tenant("t_perm_platform_admin")
    admin_user = make_user("platform_admin_user")
    admin_user.is_platform_admin = True
    admin_user.save()
    # Deliberately no Membership at all on this tenant.
    assert IsOwnerOrHOD().has_permission(request_for(admin_user, tenant), None) is True
    assert IsHeadOfFinance().has_permission(request_for(admin_user, tenant), None) is True
