"""Invoices are made automatically from the financials (Thosmamis sync_draft_invoice):
one draft kept in step; sent or paid invoices are fixed; a later increase opens a
new draft for the difference; a payment on a draft issues it."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.clearance.tests.test_clearance_ops_parity import call, make_file, make_tenant, make_user
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.finance.models import Invoice

pytestmark = pytest.mark.django_db
D = Decimal


def _save(owner, tenant, file, **figures):
    resp = call(ClearanceFileViewSet, {"patch": "update_financials"}, owner, tenant, pk=file.id,
                data={"currency": "USD", **figures})
    assert resp.status_code == 200, resp.data


def _live(file):
    return Invoice.objects.filter(clearance_file=file).exclude(invoice_status="cancelled").order_by("created_at")


def test_saving_financials_makes_and_rewrites_one_draft():
    tenant = make_tenant("t_auto_inv_draft")
    with schema_context(tenant.schema_name):
        owner = make_user("ai_owner", tenant, role="owner")
        file = make_file()
        _save(owner, tenant, file, quotation_agreed="1000", agency_fee="118")
        drafts = _live(file)
        assert drafts.count() == 1 and drafts[0].invoice_status == "draft"
        assert drafts[0].total_amount == D("1118")

        _save(owner, tenant, file, quotation_agreed="1500", agency_fee="118")
        drafts = _live(file)
        assert drafts.count() == 1 and drafts[0].total_amount == D("1618")   # same draft, rewritten


def test_sent_invoice_is_fixed_and_increase_opens_new_draft():
    tenant = make_tenant("t_auto_inv_sent")
    with schema_context(tenant.schema_name):
        owner = make_user("ai_owner2", tenant, role="owner")
        file = make_file()
        _save(owner, tenant, file, quotation_agreed="1000")
        first = _live(file).get()
        first.mark_as_sent(user=owner)

        _save(owner, tenant, file, quotation_agreed="1000", debt_note="200")
        live = list(_live(file))
        assert len(live) == 2
        assert live[0].pk == first.pk and live[0].total_amount == D("1000")    # untouched
        assert live[1].invoice_status == "draft" and live[1].total_amount == D("200")

        _save(owner, tenant, file, quotation_agreed="1000", debt_note="0")    # nothing left to bill
        assert [i.pk for i in _live(file)] == [first.pk]


def test_payment_on_a_draft_issues_it():
    tenant = make_tenant("t_auto_inv_pay")
    with schema_context(tenant.schema_name):
        owner = make_user("ai_owner3", tenant, role="owner")
        file = make_file()
        _save(owner, tenant, file, quotation_agreed="1000")
        draft = _live(file).get()
        draft.record_payment(amount=D("400"), user=owner)
        draft.refresh_from_db()
        assert draft.sent_date is not None and draft.invoice_status == "partially_paid"

        _save(owner, tenant, file, quotation_agreed="1200")                 # paid invoice stays as it is
        live = list(_live(file))
        assert live[0].total_amount == D("1000") and live[1].total_amount == D("200")
