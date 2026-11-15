"""Clearance Billing and Transport Billing: what is left to invoice, what is
owed, what is paid — and that a tab, its count and its money agree."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.clearance.models import ClearanceFile
from apps.directory.models import Client
from apps.finance.models import Invoice
from apps.finance.services import billing
from apps.finance.views.billing import (
    ClearanceBillingView, ClearanceMakeDraftView, TransportBillingView, TransportMakeDraftView,
)
from apps.sequences.services import current_year
from apps.tenants.models import Tenant
from apps.transportation.models import Trip

pytestmark = pytest.mark.django_db

D = Decimal
YESTERDAY = date.today() - timedelta(days=1)
NEXT_MONTH = date.today() + timedelta(days=30)


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_user(tenant, *, role="staff", archetype="none"):
    name = f"u{uuid.uuid4().hex[:8]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_file(client, **kwargs):
    defaults = dict(client=client, currency="USD", quotation_agreed=D("1000"), agency_fee=D("200"), debt_note=D("0"))
    defaults.update(kwargs)
    return ClearanceFile.objects.create(**defaults)


def make_trip(client, **kwargs):
    defaults = dict(client=client, origin="Dar", destination="Lusaka", currency="USD", quotation_amount=D("3000"))
    defaults.update(kwargs)
    return Trip.objects.create(**defaults)


def make_invoice(client, **kwargs):
    defaults = dict(client=client, invoice_date=date.today(), due_date=NEXT_MONTH, currency="USD",
                    invoice_status="sent", total_amount=D("100"))
    defaults.update(kwargs)
    return Invoice.objects.create(**defaults)


def get(view, user, tenant, **params):
    req = APIRequestFactory().get("/", params)
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = view.as_view()(req)
    assert resp.status_code == 200, resp.data
    return resp.data


def post(view, user, tenant, data):
    req = APIRequestFactory().post("/", data, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return view.as_view()(req)


def refs(data):
    return [row["ref"] for row in data["results"]]


# ── clearance ───────────────────────────────────────────────────────────

def test_files_stay_on_to_invoice_until_their_invoices_cover_what_was_agreed():
    tenant = make_tenant("t_bill_cl_toinv")
    user = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        untouched = make_file(client)                       # 1,200 agreed, nothing invoiced
        partly = make_file(client)
        make_invoice(client, clearance_file=partly, total_amount=D("700"), invoice_status="draft")
        covered = make_file(client)
        make_invoice(client, clearance_file=covered, total_amount=D("1200"))
        cancelled_only = make_file(client)
        make_invoice(client, clearance_file=cancelled_only, total_amount=D("1200"), invoice_status="cancelled")
        make_file(client, quotation_agreed=D("0"), agency_fee=D("0"))   # nothing agreed yet
        other_currency = make_file(client)
        make_invoice(client, clearance_file=other_currency, total_amount=D("1200"), currency="TZS")

        data = get(ClearanceBillingView, user, tenant)
        assert data["tab"] == "to_invoice"
        by_ref = {row["ref"]: row for row in data["results"]}
        assert set(by_ref) == {untouched.file_ref, partly.file_ref, cancelled_only.file_ref, other_currency.file_ref}
        assert covered.file_ref not in by_ref
        assert D(by_ref[partly.file_ref]["not_invoiced"]) == D("500")
        assert by_ref[untouched.file_ref]["kind"] == "file"
        assert by_ref[untouched.file_ref]["client_name"] == "Acme"
        assert data["counts"]["to_invoice"] == 4
        usd = next(row for row in data["summary"] if row["currency"] == "USD")
        assert D(usd["to_invoice"]) == D("1200") + D("500") + D("1200") + D("1200")


def test_invoice_tabs_counts_and_money_describe_the_same_invoices():
    tenant = make_tenant("t_bill_cl_tabs")
    user = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = make_file(client)
        draft = make_invoice(client, clearance_file=f, invoice_status="draft", total_amount=D("50"))
        unpaid = make_invoice(client, clearance_file=f, total_amount=D("100"))
        part = make_invoice(client, clearance_file=f, total_amount=D("100"), paid_amount=D("30"),
                            invoice_status="partially_paid")
        late = make_invoice(client, clearance_file=f, total_amount=D("100"), paid_amount=D("10"),
                            invoice_status="partially_paid", due_date=YESTERDAY)
        paid = make_invoice(client, clearance_file=f, total_amount=D("100"), paid_amount=D("100"),
                            invoice_status="paid", due_date=YESTERDAY)
        make_invoice(client, clearance_file=f, invoice_status="cancelled", due_date=YESTERDAY)
        make_invoice(client, total_amount=D("999"))                    # not on a file: not clearance billing
        trip = make_trip(client)
        make_invoice(client, trip=trip, invoice_type="transport", total_amount=D("999"))

        def numbers(tab):
            return {row["invoice_number"] for row in get(ClearanceBillingView, user, tenant, tab=tab)["results"]}

        assert numbers("draft") == {draft.invoice_number}
        assert numbers("owed") == {unpaid.invoice_number, part.invoice_number, late.invoice_number}
        assert numbers("overdue") == {late.invoice_number}
        assert numbers("paid") == {paid.invoice_number}
        assert len(numbers("invoices")) == 5

        data = get(ClearanceBillingView, user, tenant, tab="owed")
        assert data["counts"] == {"to_invoice": 1, "no_financials": 0, "draft": 1, "owed": 3, "overdue": 1, "paid": 1,
                                  "invoices": 5, "payments": 0}
        usd = data["summary"][0]
        assert D(usd["owed"]) == D("100") + D("70") + D("90")
        assert D(usd["overdue"]) == D("90")
        assert D(usd["ageing"]["current"]) == D("170")
        assert D(usd["ageing"]["d1_30"]) == D("90")
        states = {row["invoice_number"]: row["state"] for row in data["results"]}
        assert states == {unpaid.invoice_number: "unpaid", part.invoice_number: "part_paid", late.invoice_number: "overdue"}
        late_row = next(row for row in data["results"] if row["invoice_number"] == late.invoice_number)
        assert late_row["days_overdue"] == 1
        assert late_row["ref"] == f.file_ref and late_row["source_id"] == str(f.id)


def test_filters_year_client_currency_and_search():
    tenant = make_tenant("t_bill_cl_filters")
    user = make_user(tenant)
    with schema_context(tenant.schema_name):
        acme = Client.objects.create(name="Acme Imports")
        zed = Client.objects.create(name="Zed Trading")
        this_year = make_file(acme)
        last_year = make_file(acme, file_number=77, file_year=current_year() - 1)
        tzs = make_file(zed, currency="TZS")
        inv = make_invoice(zed, clearance_file=tzs, currency="TZS", total_amount=D("10"))

        assert set(refs(get(ClearanceBillingView, user, tenant))) == {this_year.file_ref, tzs.file_ref}
        assert refs(get(ClearanceBillingView, user, tenant, year=str(current_year() - 1))) == [last_year.file_ref]
        assert len(refs(get(ClearanceBillingView, user, tenant, year="all"))) == 3
        assert refs(get(ClearanceBillingView, user, tenant, client=str(zed.id))) == [tzs.file_ref]
        assert refs(get(ClearanceBillingView, user, tenant, currency="tzs")) == [tzs.file_ref]
        assert refs(get(ClearanceBillingView, user, tenant, search="zed")) == [tzs.file_ref]
        assert refs(get(ClearanceBillingView, user, tenant, search=this_year.file_ref)) == [this_year.file_ref]
        found = get(ClearanceBillingView, user, tenant, tab="invoices", search=inv.invoice_number)
        assert [row["invoice_number"] for row in found["results"]] == [inv.invoice_number]
        both = get(ClearanceBillingView, user, tenant)["summary"]
        assert [row["currency"] for row in both] == ["TZS", "USD"]     # never added together


def test_make_draft_invoices_what_is_left_and_only_once():
    tenant = make_tenant("t_bill_cl_draft")
    finance = make_user(tenant, archetype="finance")
    staff = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = make_file(client, debt_note=D("50"))

        denied = post(ClearanceMakeDraftView, staff, tenant, {"clearance_file": str(f.id)})
        assert denied.status_code == 403

        resp = post(ClearanceMakeDraftView, finance, tenant, {"clearance_file": str(f.id)})
        assert resp.status_code == 201, resp.data
        invoice = Invoice.objects.get(pk=resp.data["id"])
        assert invoice.invoice_status == "draft" and invoice.clearance_file_id == f.id
        assert invoice.currency == "USD" and invoice.client_id == client.id
        assert invoice.total_amount == D("1250")
        assert [line.total_amount for line in invoice.line_items.all()] == [D("1000"), D("200"), D("50")]
        assert resp.data["clearance_file_ref"] == f.file_ref

        again = post(ClearanceMakeDraftView, finance, tenant, {"clearance_file": str(f.id)})
        assert again.status_code == 400
        assert Invoice.objects.filter(clearance_file=f).count() == 1
        assert refs(get(ClearanceBillingView, finance, tenant)) == []

        # The agreement grows after invoicing: the next draft is just the balance.
        f.agency_fee = D("300")
        f.save(update_fields=["agency_fee", "updated_at"])
        second = post(ClearanceMakeDraftView, finance, tenant, {"clearance_file": str(f.id)})
        assert second.status_code == 201, second.data
        assert D(second.data["total_amount"]) == D("100")

        missing = post(ClearanceMakeDraftView, finance, tenant, {})
        assert missing.status_code == 400


# ── transport ───────────────────────────────────────────────────────────

def test_transport_billing_lists_trips_to_invoice_and_trip_invoices():
    tenant = make_tenant("t_bill_tr")
    owner = make_user(tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Zed Haulage")
        open_trip = make_trip(client)
        billed = make_trip(client)
        owed = make_invoice(client, trip=billed, invoice_type="transport", total_amount=D("3000"), due_date=YESTERDAY)
        make_trip(client, trip_status="cancelled")
        make_trip(client, quotation_amount=D("0"))
        f = make_file(client)
        make_invoice(client, clearance_file=f, total_amount=D("1200"))     # clearance: not on this page

        data = get(TransportBillingView, owner, tenant)
        assert refs(data) == [open_trip.reference]
        assert data["results"][0]["kind"] == "trip"
        assert D(data["results"][0]["not_invoiced"]) == D("3000")
        assert data["counts"] == {"to_invoice": 1, "no_financials": 1, "draft": 0, "owed": 1, "overdue": 1, "paid": 0,
                                  "invoices": 1, "payments": 0}

        overdue = get(TransportBillingView, owner, tenant, tab="overdue")["results"]
        assert [row["invoice_number"] for row in overdue] == [owed.invoice_number]
        assert overdue[0]["ref"] == billed.reference

        resp = post(TransportMakeDraftView, owner, tenant, {"trip": str(open_trip.id)})
        assert resp.status_code == 201, resp.data
        assert D(resp.data["total_amount"]) == D("3000")
        assert resp.data["trip_reference"] == open_trip.reference
        assert resp.data["invoice_type"] == "transport"
        assert refs(get(TransportBillingView, owner, tenant)) == []


def test_unknown_tab_is_refused_and_tenants_see_only_their_own():
    tenant_a = make_tenant("t_bill_iso_a")
    tenant_b = make_tenant("t_bill_iso_b")
    user_a = make_user(tenant_a, archetype="finance")
    user_b = make_user(tenant_b, archetype="finance")
    with schema_context(tenant_a.schema_name):
        f = make_file(Client.objects.create(name="Acme"))
        req = APIRequestFactory().get("/", {"tab": "nonsense"})
        req.tenant = tenant_a
        force_authenticate(req, user=user_a)
        assert ClearanceBillingView.as_view()(req).status_code == 400
    with schema_context(tenant_b.schema_name):
        data = get(ClearanceBillingView, user_b, tenant_b, year="all")
        assert data["results"] == [] and data["summary"] == []
        assert post(ClearanceMakeDraftView, user_b, tenant_b, {"clearance_file": str(f.id)}).status_code == 400
        with pytest.raises(ValueError):
            billing.make_draft("clearance", f.id)
    with schema_context(tenant_a.schema_name):
        outsider = post(ClearanceMakeDraftView, user_b, tenant_a, {"clearance_file": str(f.id)})
        assert outsider.status_code == 403


# ── Thosmamis tabs: No financials, the status filter, bulk actions ──────

from apps.finance.views.billing import ClearanceMakeDraftsView, ClearanceMarkSentView  # noqa: E402


def test_no_financials_tab_lists_files_with_nothing_agreed():
    tenant = make_tenant("t_bill_nofin")
    finance = make_user(tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        empty = make_file(client, quotation_agreed=D("0"), agency_fee=D("0"))
        billed = make_file(client)
        data = get(ClearanceBillingView, finance, tenant, tab="no_financials")
        assert refs(data) == [empty.file_ref]
        assert data["results"][0]["stage"] == empty.get_file_status_display()
        assert data["counts"]["no_financials"] == 1
        assert billed.file_ref in refs(get(ClearanceBillingView, finance, tenant, tab="to_invoice"))


def test_invoices_tab_status_filter_keeps_the_tab_counts():
    tenant = make_tenant("t_bill_status")
    finance = make_user(tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = make_file(client)
        unpaid = make_invoice(client, clearance_file=f, invoice_number="INV-U")
        part = make_invoice(client, clearance_file=f, invoice_number="INV-P", paid_amount=D("40"))
        draft = make_invoice(client, clearance_file=f, invoice_number="INV-D", invoice_status="draft")

        def numbers(status):
            data = get(ClearanceBillingView, finance, tenant, tab="invoices", status=status)
            return {row["invoice_number"] for row in data["results"]}, data["counts"]["invoices"]

        assert numbers("unpaid") == ({unpaid.invoice_number}, 3)
        assert numbers("part_paid") == ({part.invoice_number}, 3)
        assert numbers("draft") == ({draft.invoice_number}, 3)
        assert numbers("owed")[0] == {unpaid.invoice_number, part.invoice_number}


def test_bulk_make_drafts_and_mark_sent():
    tenant = make_tenant("t_bill_bulk")
    finance = make_user(tenant, archetype="finance")
    owner = make_user(tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        a, b = make_file(client), make_file(client)
        done = post(ClearanceMakeDraftsView, finance, tenant, {"ids": [str(a.id), str(b.id), str(a.id)]})
        assert done.status_code == 200, done.data
        assert done.data["made"] == 2 and len(done.data["skipped"]) == 1  # the repeat is skipped
        drafts = list(Invoice.objects.filter(invoice_status="draft").values_list("id", flat=True))
        assert len(drafts) == 2

        assert post(ClearanceMarkSentView, finance, tenant, {"invoice_ids": [str(i) for i in drafts]}).status_code == 403
        sent = post(ClearanceMarkSentView, owner, tenant, {"invoice_ids": [str(i) for i in drafts]})
        assert sent.status_code == 200 and sent.data["sent"] == 2
        assert not Invoice.objects.filter(invoice_status="draft").exists()
