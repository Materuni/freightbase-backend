"""Module 1 / Phase B — Branch model + access control."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.accounts.models import User
from apps.branches.exceptions import InsufficientBalance
from apps.branches.models import Branch, BranchAuthorization
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password="x")


# ── Branch balance helpers ───────────────────────────────────────────────

def test_branch_balances_default_zero():
    tenant = make_tenant("t_branch_zero")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ1")
        assert branch.balance_tzs == Decimal("0.00")
        assert branch.balance_usd == Decimal("0.00")
        assert branch.balance_kwacha == Decimal("0.00")


def test_get_balance_by_currency_resolves_aliases():
    tenant = make_tenant("t_branch_aliases")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(
            name="HQ", branch_code="HQ2",
            balance_tzs=Decimal("100"), balance_usd=Decimal("50"), balance_kwacha=Decimal("25"),
        )
        assert branch.get_balance_by_currency("TZS") == Decimal("100")
        assert branch.get_balance_by_currency("Tsh") == Decimal("100")
        assert branch.get_balance_by_currency("USD") == Decimal("50")
        assert branch.get_balance_by_currency("Dollar") == Decimal("50")
        assert branch.get_balance_by_currency("ZMW") == Decimal("25")
        assert branch.get_balance_by_currency("Kwacha") == Decimal("25")
        assert branch.get_balance_by_currency("EUR") == Decimal("0.00")


def test_update_balance_add():
    tenant = make_tenant("t_branch_add")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ3")
        branch.update_balance("USD", Decimal("100"), operation="add")
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("100")


def test_update_balance_subtract_raises_when_insufficient():
    tenant = make_tenant("t_branch_insufficient")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ4", balance_usd=Decimal("50"))
        with pytest.raises(InsufficientBalance):
            branch.update_balance("USD", Decimal("100"), operation="subtract")
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("50")  # untouched on rejection


def test_update_balance_subtract_succeeds_when_sufficient():
    tenant = make_tenant("t_branch_sufficient")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ5", balance_usd=Decimal("100"))
        branch.update_balance("USD", Decimal("40"), operation="subtract")
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("60")


# ── Access control ───────────────────────────────────────────────────────

def test_can_operate_in_branch_true_for_manager():
    tenant = make_tenant("t_branch_manager")
    manager = make_user("branch_manager")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ6", manager=manager)
        assert manager.can_operate_in_branch(branch) is True


def test_can_operate_in_branch_true_for_authorized_user():
    tenant = make_tenant("t_branch_authorized")
    staff = make_user("branch_staff")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ7")
        BranchAuthorization.objects.create(branch=branch, user=staff)
        assert staff.can_operate_in_branch(branch) is True


def test_can_operate_in_branch_false_for_unrelated_user():
    tenant = make_tenant("t_branch_unrelated")
    stranger = make_user("branch_stranger")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ8")
        assert stranger.can_operate_in_branch(branch) is False


def test_can_operate_in_branch_true_for_platform_admin():
    tenant = make_tenant("t_branch_platform_admin")
    admin_user = make_user("branch_platform_admin")
    admin_user.is_platform_admin = True
    admin_user.save()
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQ9")
        assert admin_user.can_operate_in_branch(branch) is True


def test_get_accessible_branches_returns_only_managed_and_authorized():
    tenant = make_tenant("t_branch_accessible")
    user = make_user("branch_accessible_user")
    with schema_context(tenant.schema_name):
        managed = Branch.objects.create(name="Managed", branch_code="MGD", manager=user)
        authorized = Branch.objects.create(name="Authorized", branch_code="AUTH")
        BranchAuthorization.objects.create(branch=authorized, user=user)
        Branch.objects.create(name="Unrelated", branch_code="UNR")

        accessible = set(user.get_accessible_branches().values_list("branch_code", flat=True))
        assert accessible == {"MGD", "AUTH"}


def test_get_primary_branch_is_first_accessible_by_name():
    tenant = make_tenant("t_primary_branch")
    user = make_user("primary_branch_user")
    with schema_context(tenant.schema_name):
        Branch.objects.create(name="Zulu", branch_code="ZUL", manager=user)
        Branch.objects.create(name="Alpha", branch_code="ALP")
        BranchAuthorization.objects.create(branch=Branch.objects.get(branch_code="ALP"), user=user)
        Branch.objects.create(name="Unrelated", branch_code="UNR")

        primary = user.get_primary_branch()
        assert primary is not None
        assert primary.branch_code == "ALP"

        outsider = make_user("no_branch_user")
        assert outsider.get_primary_branch() is None


def test_get_primary_branch_prefers_authorization_over_managed():
    """Team → Users attaches a payment branch via BranchAuthorization; that
    wins over being manager of a differently-named branch."""
    tenant = make_tenant("t_primary_prefers_auth")
    user = make_user("primary_prefers_auth_user")
    with schema_context(tenant.schema_name):
        Branch.objects.create(name="Alpha", branch_code="ALP2", manager=user)
        assigned = Branch.objects.create(name="Zulu", branch_code="ZUL2")
        BranchAuthorization.objects.create(branch=assigned, user=user)

        primary = user.get_primary_branch()
        assert primary is not None
        assert primary.branch_code == "ZUL2"


# ── Cross-tenant isolation ───────────────────────────────────────────────

def test_branch_rows_isolated_across_tenant_schemas():
    """The same branch_code in two different tenants must not collide or
    leak — Branch's tenant-app placement means each tenant has its own
    physically separate table, not a shared table filtered by tenant FK."""
    tenant_a = make_tenant("t_branch_iso_a")
    tenant_b = make_tenant("t_branch_iso_b")

    with schema_context(tenant_a.schema_name):
        Branch.objects.create(name="Tenant A HQ", branch_code="HQ", balance_usd=Decimal("500"))

    with schema_context(tenant_b.schema_name):
        # Same branch_code as tenant A — must be allowed, since it's a
        # separate schema, not a unique constraint collision.
        Branch.objects.create(name="Tenant B HQ", branch_code="HQ", balance_usd=Decimal("10"))
        names = list(Branch.objects.values_list("name", flat=True))
        assert names == ["Tenant B HQ"]
        assert Branch.objects.get(branch_code="HQ").balance_usd == Decimal("10")

    with schema_context(tenant_a.schema_name):
        assert list(Branch.objects.values_list("name", flat=True)) == ["Tenant A HQ"]
        assert Branch.objects.get(branch_code="HQ").balance_usd == Decimal("500")


def test_branch_authorization_isolated_across_tenant_schemas():
    tenant_a = make_tenant("t_branchauth_iso_a")
    tenant_b = make_tenant("t_branchauth_iso_b")
    user = make_user("cross_tenant_branch_user")

    with schema_context(tenant_a.schema_name):
        branch_a = Branch.objects.create(name="A HQ", branch_code="AHQ")
        BranchAuthorization.objects.create(branch=branch_a, user=user)
        assert user.can_operate_in_branch(branch_a) is True

    with schema_context(tenant_b.schema_name):
        # No BranchAuthorization row in tenant B's schema for this user at all.
        branch_b = Branch.objects.create(name="B HQ", branch_code="BHQ")
        assert user.can_operate_in_branch(branch_b) is False
        assert BranchAuthorization.objects.count() == 0
