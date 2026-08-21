"""Module 5 / Phase D -- projected EOM preview/generate, PDF, bank TXT."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.finance.models import Loan, PayrollProfile, Salary
from apps.finance.views.salary import SalaryViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none", first_name="", last_name=""):
    user = User.objects.create_user(
        username=username, email=f"{username}@example.com", password="x",
        first_name=first_name or username, last_name=last_name or "User",
    )
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def call(view_cls, method_map, user, tenant, pk=None, data=None, query=""):
    http_method = list(method_map)[0]
    path = f"/{query}" if query else "/"
    factory = APIRequestFactory()
    if http_method == "get":
        req = factory.get(path)
    else:
        req = getattr(factory, http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def _fully_approved_paid_loan(employee, tenant):
    prefix = tenant.schema_name
    guarantor = make_user(f"{prefix}_guar", tenant)
    hod = make_user(f"{prefix}_hod", tenant, archetype="hod")
    accountant = make_user(f"{prefix}_acc", tenant, archetype="finance")
    management = make_user(f"{prefix}_mgmt", tenant, role="owner")
    loan = Loan.objects.create(
        employee=employee, guarantor=guarantor, amount=Decimal("300000"),
        start_date=date(2026, 1, 1), loan_term_months=3,
    )
    loan.approve_at_level(level="guarantor", action="approve", user=guarantor)
    loan.approve_at_level(level="hod", action="approve", user=hod)
    loan.approve_at_level(level="accountant", action="approve", user=accountant)
    loan.approve_at_level(level="management", action="approve", user=management)
    loan.refresh_from_db()
    loan.payment_status = "paid"
    loan.save()
    return loan


def test_projected_eom_excludes_existing_salary_and_zero_base():
    tenant = make_tenant("t_eom_preview")
    staff = make_user("eom_staff", tenant)
    with schema_context(tenant.schema_name):
        included = make_user("eom_inc", tenant, first_name="In", last_name="Cluded")
        already = make_user("eom_alr", tenant)
        zero = make_user("eom_zero", tenant)
        PayrollProfile.objects.create(employee=included, base_salary=Decimal("850000"), payment_method="bank", account_number="111")
        PayrollProfile.objects.create(employee=already, base_salary=Decimal("900000"), payment_method="bank", account_number="222")
        PayrollProfile.objects.create(employee=zero, base_salary=Decimal("0"), payment_method="bank", account_number="333")
        Salary.objects.create(employee=already, month=8, year=2026, base_salary=Decimal("900000"))
        resp = call(SalaryViewSet, {"get": "projected_eom"}, staff, tenant, query="?month=8&year=2026")
        assert resp.status_code == 200, resp.data
        ids = [row["employee"]["id"] for row in resp.data["employees"]]
        assert str(included.id) in ids
        assert str(already.id) not in ids
        assert str(zero.id) not in ids
        assert resp.data["summary"]["total_employees"] == 1


def test_projected_eom_deductions_match_calculate_deductions():
    tenant = make_tenant("t_eom_ded")
    finance_user = make_user("eom_fin_ded", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("eom_emp_ded", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("1000000"))
        _fully_approved_paid_loan(employee, tenant)
        unsaved = Salary(employee=employee, month=8, year=2026)
        expected = unsaved.calculate_deductions()
        resp = call(SalaryViewSet, {"get": "projected_eom"}, finance_user, tenant, query="?month=8&year=2026")
        assert resp.status_code == 200
        row = resp.data["employees"][0]
        assert Decimal(row["deductions"]) == expected
        assert row["loan_deductions"]
        assert Decimal(row["net_salary"]) == Decimal("1000000") - expected


def test_generate_from_projected_creates_preapproved_salary():
    tenant = make_tenant("t_eom_gen")
    finance_user = make_user("eom_fin_gen", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("eom_emp_gen", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("750000"), payment_method="cash")
        resp = call(SalaryViewSet, {"post": "generate_from_projected"}, finance_user, tenant, data={
            "month": 8, "year": 2026, "employee_ids": [str(employee.id)],
        })
        assert resp.status_code == 201, resp.data
        assert resp.data["created_count"] == 1
        salary = Salary.objects.get(employee=employee, month=8, year=2026)
        assert salary.approval_status == "approved"
        assert salary.payment_status == "not_paid"
        assert salary.payment_method == "cash"
        assert salary.approved_by_id == finance_user.id
        assert "physically signed" in salary.approval_notes


def test_generate_from_projected_errors_on_duplicate_without_creating_second():
    tenant = make_tenant("t_eom_dup")
    finance_user = make_user("eom_fin_dup", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("eom_emp_dup", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("500000"))
        Salary.objects.create(employee=employee, month=8, year=2026, base_salary=Decimal("500000"))
        resp = call(SalaryViewSet, {"post": "generate_from_projected"}, finance_user, tenant, data={
            "month": 8, "year": 2026, "employee_ids": [str(employee.id)],
        })
        assert resp.status_code == 200
        assert resp.data["created_count"] == 0
        assert resp.data["error_count"] == 1
        assert Salary.objects.filter(employee=employee, month=8, year=2026).count() == 1


def test_generate_rejects_mixed_currency():
    tenant = make_tenant("t_eom_fx")
    finance_user = make_user("eom_fin_fx", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        a = make_user("eom_fx_a", tenant)
        b = make_user("eom_fx_b", tenant)
        PayrollProfile.objects.create(employee=a, base_salary=Decimal("100"), currency="TZS")
        PayrollProfile.objects.create(employee=b, base_salary=Decimal("100"), currency="USD")
        resp = call(SalaryViewSet, {"post": "generate_from_projected"}, finance_user, tenant, data={
            "month": 8, "year": 2026,
        })
        assert resp.status_code == 400
        assert "currencies" in resp.data["detail"].lower()
        assert Salary.objects.filter(month=8, year=2026).count() == 0


def test_generate_is_finance_only():
    tenant = make_tenant("t_eom_perm")
    staff = make_user("eom_staff_perm", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("eom_emp_perm", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("100"))
        resp = call(SalaryViewSet, {"post": "generate_from_projected"}, staff, tenant, data={"month": 8, "year": 2026})
        assert resp.status_code == 403


def test_projected_eom_cross_tenant_isolation():
    tenant_a = make_tenant("t_eom_iso_a")
    tenant_b = make_tenant("t_eom_iso_b")
    finance_b = make_user("eom_fin_iso_b", tenant_b, archetype="finance")
    with schema_context(tenant_a.schema_name):
        emp_a = make_user("eom_emp_iso_a", tenant_a)
        PayrollProfile.objects.create(employee=emp_a, base_salary=Decimal("999999"))
    with schema_context(tenant_b.schema_name):
        resp = call(SalaryViewSet, {"get": "projected_eom"}, finance_b, tenant_b, query="?month=8&year=2026")
        assert resp.status_code == 200
        assert resp.data["employees"] == []


def test_recalculate_deductions_http():
    tenant = make_tenant("t_eom_recalc")
    finance_user = make_user("eom_fin_recalc", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("eom_emp_recalc", tenant)
        salary = Salary.objects.create(employee=employee, month=8, year=2026, base_salary=Decimal("1000000"), deductions=Decimal("0"))
        _fully_approved_paid_loan(employee, tenant)
        resp = call(SalaryViewSet, {"post": "recalculate_deductions"}, finance_user, tenant, pk=salary.id)
        assert resp.status_code == 200, resp.data
        salary.refresh_from_db()
        assert salary.deductions > 0


def test_bulk_export_txt_happy_path():
    tenant = make_tenant("t_txt_ok")
    finance_user = make_user("txt_fin", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("txt_emp", tenant, first_name="Jane", last_name="Doe")
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("850000"), payment_method="bank", account_number="0123456789")
        salary = Salary.objects.create(
            employee=employee, month=8, year=2026, base_salary=Decimal("850000"),
            approval_status="approved",
        )
        resp = call(SalaryViewSet, {"post": "bulk_export_txt"}, finance_user, tenant, data={"salary_ids": [str(salary.id)]})
        assert resp.status_code == 200
        body = resp.content.decode("utf-8")
        assert body.splitlines()[0] == "Sno,Beneficiary Name,Beneficiary Account Number,Amount,Bank Name,Branch name,Description"
        assert "JANE DOE" in body
        assert "0123456789" in body
        assert ",3,3," in body
        assert "Salary for August 2026" in body
        assert 'filename="salaries_bulk_2026_08.txt"' in resp["Content-Disposition"]


def test_bulk_export_txt_rejects_missing_account_and_non_bank():
    tenant = make_tenant("t_txt_bad")
    finance_user = make_user("txt_fin_bad", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        missing = make_user("txt_miss", tenant)
        cash_emp = make_user("txt_cash", tenant)
        PayrollProfile.objects.create(employee=missing, base_salary=Decimal("100"), payment_method="bank", account_number="")
        PayrollProfile.objects.create(employee=cash_emp, base_salary=Decimal("100"), payment_method="cash", account_number="99")
        s_missing = Salary.objects.create(employee=missing, month=8, year=2026, base_salary=Decimal("100"), approval_status="approved")
        s_cash = Salary.objects.create(employee=cash_emp, month=8, year=2026, base_salary=Decimal("100"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "bulk_export_txt"}, finance_user, tenant, data={"salary_ids": [str(s_missing.id)]})
        assert resp.status_code == 400
        assert "employees_missing_account_number" in resp.data
        resp = call(SalaryViewSet, {"post": "bulk_export_txt"}, finance_user, tenant, data={"salary_ids": [str(s_cash.id)]})
        assert resp.status_code == 400
        assert "employees_with_non_bank_payment_method" in resp.data


def test_bulk_export_txt_rejects_mixed_month():
    tenant = make_tenant("t_txt_mix")
    finance_user = make_user("txt_fin_mix", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("txt_mix_emp", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("100"), payment_method="bank", account_number="1")
        s1 = Salary.objects.create(employee=employee, month=7, year=2026, base_salary=Decimal("100"), approval_status="approved")
        other = make_user("txt_mix_emp2", tenant)
        PayrollProfile.objects.create(employee=other, base_salary=Decimal("100"), payment_method="bank", account_number="2")
        s2 = Salary.objects.create(employee=other, month=8, year=2026, base_salary=Decimal("100"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "bulk_export_txt"}, finance_user, tenant, data={"salary_ids": [str(s1.id), str(s2.id)]})
        assert resp.status_code == 400
        assert "same month" in resp.data["detail"].lower()


def test_projected_eom_preview_pdf_or_503():
    tenant = make_tenant("t_eom_pdf")
    finance_user = make_user("eom_pdf_fin", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("eom_pdf_emp", tenant)
        PayrollProfile.objects.create(employee=employee, base_salary=Decimal("100"))
        with patch("apps.finance.services.projected_eom.render_projected_eom_pdf", return_value=b"%PDF-fake"):
            resp = call(SalaryViewSet, {"get": "projected_eom_preview"}, finance_user, tenant, query="?month=8&year=2026")
            assert resp.status_code == 200
            assert resp["Content-Type"] == "application/pdf"
            assert resp.content.startswith(b"%PDF")


def test_projected_eom_preview_503_when_weasyprint_missing():
    tenant = make_tenant("t_eom_pdf_503")
    finance_user = make_user("eom_pdf_503", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        with patch("apps.finance.services.projected_eom.render_projected_eom_pdf", side_effect=ImportError("WeasyPrint missing")):
            resp = call(SalaryViewSet, {"get": "projected_eom_preview"}, finance_user, tenant, query="?month=8&year=2026")
            assert resp.status_code == 503
