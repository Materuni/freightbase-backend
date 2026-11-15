"""Record financials: Finance / owner / admin at any stage; not Declaration staff."""
from decimal import Decimal

from django_tenants.utils import schema_context
import pytest

from apps.clearance.tests.test_clearance_ops_parity import call, make_file, make_tenant, make_user
from apps.clearance.views.clearance_files import ClearanceFileViewSet

pytestmark = pytest.mark.django_db

FIGURES = {"currency": "USD", "quotation_agreed": "4500", "agency_fee": "590", "debt_note": "120", "dollar_rate": "2550"}


def test_finance_user_records_financials():
    tenant = make_tenant("t_clr_fin_ok")
    with schema_context(tenant.schema_name):
        finance = make_user("fin_staff", tenant, department_category="finance")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, finance, tenant, pk=file.id, data=FIGURES)
        assert resp.status_code == 200, resp.data
        file.refresh_from_db()
        assert file.quotation_agreed == Decimal("4500")
        assert file.agency_fee == Decimal("590")
        assert file.dollar_rate == Decimal("2550")
        assert resp.data["action_permissions"]["can_edit_financials"] is True


def test_owner_records_financials_and_blank_rate_clears_it():
    tenant = make_tenant("t_clr_fin_owner")
    with schema_context(tenant.schema_name):
        owner = make_user("fin_owner", tenant, role="owner")
        file = make_file(dollar_rate=Decimal("2500"))
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, owner, tenant, pk=file.id,
                    data={"quotation_agreed": "100", "dollar_rate": ""})
        assert resp.status_code == 200, resp.data
        file.refresh_from_db()
        assert file.quotation_agreed == Decimal("100")
        assert file.dollar_rate is None


def test_declaration_staff_cannot_record_financials():
    tenant = make_tenant("t_clr_fin_no")
    with schema_context(tenant.schema_name):
        staff = make_user("decl_staff", tenant, department_category="declaration")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, staff, tenant, pk=file.id, data=FIGURES)
        assert resp.status_code == 403
        detail = call(ClearanceFileViewSet, {"get": "retrieve"}, staff, tenant, pk=file.id)
        assert detail.data["action_permissions"]["can_edit_financials"] is False


def test_record_financials_requires_a_field():
    tenant = make_tenant("t_clr_fin_empty")
    with schema_context(tenant.schema_name):
        owner = make_user("fin_owner2", tenant, role="owner")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, owner, tenant, pk=file.id, data={})
        assert resp.status_code == 400


def test_debt_note_alone_is_refused():
    tenant = make_tenant("t_clr_fin_debt")
    with schema_context(tenant.schema_name):
        owner = make_user("fin_owner3", tenant, role="owner")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, owner, tenant, pk=file.id,
                    data={"currency": "USD", "quotation_agreed": "0", "agency_fee": "0", "debt_note": "300"})
        assert resp.status_code == 400
        assert "debt_note" in resp.data


def test_debt_note_with_agency_fee_is_fine():
    tenant = make_tenant("t_clr_fin_debt_ok")
    with schema_context(tenant.schema_name):
        owner = make_user("fin_owner4", tenant, role="owner")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, owner, tenant, pk=file.id,
                    data={"currency": "USD", "agency_fee": "590", "debt_note": "300"})
        assert resp.status_code == 200, resp.data
