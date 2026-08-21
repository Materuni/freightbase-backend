"""Module 5 / Phase D -- tenant-scoped PayrollProfile."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.finance.models import PayrollProfile
from apps.finance.views.payroll_profile import PayrollProfileViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_finance_can_create_payroll_profile():
    tenant = make_tenant("t_pp_create")
    finance_user = make_user("pp_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("pp_emp1", tenant)
        resp = call(PayrollProfileViewSet, {"post": "create"}, finance_user, tenant, data={
            "employee": str(employee.id), "base_salary": "850000", "currency": "TZS",
            "payment_method": "bank", "account_number": "0123456789",
        })
        assert resp.status_code == 201, resp.data
        assert resp.data["base_salary"] == "850000.00"
        assert PayrollProfile.objects.filter(employee=employee).exists()


def test_staff_cannot_create_payroll_profile():
    tenant = make_tenant("t_pp_staff")
    staff = make_user("pp_staff1", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("pp_emp2", tenant)
        resp = call(PayrollProfileViewSet, {"post": "create"}, staff, tenant, data={
            "employee": str(employee.id), "base_salary": "1000", "currency": "TZS",
        })
        assert resp.status_code == 403


def test_owner_can_create_payroll_profile():
    tenant = make_tenant("t_pp_owner")
    owner = make_user("pp_own1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        employee = make_user("pp_emp3", tenant)
        resp = call(PayrollProfileViewSet, {"post": "create"}, owner, tenant, data={
            "employee": str(employee.id), "base_salary": "500000", "currency": "TZS",
        })
        assert resp.status_code == 201, resp.data


def test_one_profile_per_employee():
    tenant = make_tenant("t_pp_uniq")
    with schema_context(tenant.schema_name):
        employee = make_user("pp_emp4", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("1"))
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                PayrollProfile.objects.create(employee=employee, base_salary=Decimal("2"))


def test_mine_returns_own_profile():
    tenant = make_tenant("t_pp_mine")
    with schema_context(tenant.schema_name):
        employee = make_user("pp_emp5", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("200000"), account_number="99")
        resp = call(PayrollProfileViewSet, {"get": "mine"}, employee, tenant)
        assert resp.status_code == 200
        assert resp.data["account_number"] == "99"


def test_payroll_profile_cross_tenant_isolation():
    tenant_a = make_tenant("t_pp_iso_a")
    tenant_b = make_tenant("t_pp_iso_b")
    finance_b = make_user("pp_fin_b", tenant_b, archetype="finance")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("pp_emp_a", tenant_a)
        profile = PayrollProfile.objects.create(employee=employee_a, base_salary=Decimal("100"))
        profile_id = str(profile.id)
    with schema_context(tenant_b.schema_name):
        resp = call(PayrollProfileViewSet, {"get": "list"}, finance_b, tenant_b)
        rows = resp.data["results"] if isinstance(resp.data, dict) and "results" in resp.data else resp.data
        ids = [row["id"] for row in rows]
        assert profile_id not in ids
        resp = call(PayrollProfileViewSet, {"get": "retrieve"}, finance_b, tenant_b, pk=profile_id)
        assert resp.status_code in (404, 403)


def test_bulk_upsert_creates_and_updates():
    tenant = make_tenant("t_pp_bulk")
    finance_user = make_user("pp_bulk_fin", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        emp_new = make_user("pp_bulk_new", tenant)
        emp_old = make_user("pp_bulk_old", tenant)
        PayrollProfile.objects.create(employee=emp_old, base_salary=Decimal("100000"), payment_method="cash")
        resp = call(PayrollProfileViewSet, {"post": "bulk_upsert"}, finance_user, tenant, data={
            "profiles": [
                {"employee": str(emp_new.id), "base_salary": "850000", "currency": "TZS", "payment_method": "bank", "account_number": "111"},
                {"employee": str(emp_old.id), "base_salary": "200000", "currency": "TZS", "payment_method": "bank", "account_number": "222"},
            ],
        })
        assert resp.status_code == 200, resp.data
        assert resp.data["created"] == 1
        assert resp.data["updated"] == 1
        emp_old_profile = PayrollProfile.objects.get(employee=emp_old)
        assert emp_old_profile.base_salary == Decimal("200000")
        assert emp_old_profile.payment_method == "bank"
        assert PayrollProfile.objects.get(employee=emp_new).account_number == "111"


def test_bulk_upsert_staff_forbidden():
    tenant = make_tenant("t_pp_bulk_staff")
    staff = make_user("pp_bulk_staff", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("pp_bulk_emp", tenant)
        resp = call(PayrollProfileViewSet, {"post": "bulk_upsert"}, staff, tenant, data={
            "profiles": [{"employee": str(employee.id), "base_salary": "1", "currency": "TZS"}],
        })
        assert resp.status_code == 403


def test_bulk_upsert_rejects_duplicate_employee():
    tenant = make_tenant("t_pp_bulk_dup")
    finance_user = make_user("pp_bulk_dup_fin", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("pp_bulk_dup_emp", tenant)
        resp = call(PayrollProfileViewSet, {"post": "bulk_upsert"}, finance_user, tenant, data={
            "profiles": [
                {"employee": str(employee.id), "base_salary": "1", "currency": "TZS"},
                {"employee": str(employee.id), "base_salary": "2", "currency": "TZS"},
            ],
        })
        assert resp.status_code == 400


def test_bulk_upsert_rejects_non_member_and_saves_nothing():
    tenant_a = make_tenant("t_pp_bulk_mem_a")
    tenant_b = make_tenant("t_pp_bulk_mem_b")
    finance_a = make_user("pp_bulk_mem_fin", tenant_a, archetype="finance")
    outsider = make_user("pp_bulk_outsider", tenant_b)
    with schema_context(tenant_a.schema_name):
        insider = make_user("pp_bulk_insider", tenant_a)
        resp = call(PayrollProfileViewSet, {"post": "bulk_upsert"}, finance_a, tenant_a, data={
            "profiles": [
                {"employee": str(insider.id), "base_salary": "500000", "currency": "TZS"},
                {"employee": str(outsider.id), "base_salary": "500000", "currency": "TZS"},
            ],
        })
        assert resp.status_code == 400
        assert not PayrollProfile.objects.filter(employee=insider).exists()

