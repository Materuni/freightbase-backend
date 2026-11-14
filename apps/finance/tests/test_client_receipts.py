"""Client receipts: money received once, split across the client's invoices,
with what is left kept as the client's credit."""
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.clearance.models import ClearanceFile
from apps.directory.models import Client
from apps.finance.models import ClientReceipt, Invoice, Payment
from apps.finance.services import receipts
from apps.finance.views.payments import PaymentViewSet
from apps.finance.views.receipts import ClientReceiptViewSet
from apps.sequences.services import current_year
from apps.tenants.models import Tenant
from apps.transportation.models import Trip, TripPayment
from apps.transportation.services.trip_financial_summary import get_trip_financial_summary

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]
D = Decimal


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_user(tenant, *, role="staff", archetype="finance"):
    name = f"u{uuid.uuid4().hex[:8]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_invoice(client, total="100", **kwargs):
    defaults = dict(client=client, invoice_date=date.today(), due_date=date.today() + timedelta(days=30),
                    currency="USD", invoice_status="sent", sent_date=date.today(), total_amount=D(total))
    defaults.update(kwargs)
    return Invoice.objects.create(**defaults)


def call(action, method, user, tenant, data=None, pk=None, headers=None):
    factory = APIRequestFactory()
    req = (factory.get("/", data or {}) if method == "get"
           else factory.post("/", data or {}, format="json", headers=headers or {}))
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = ClientReceiptViewSet.as_view({method: action})
    return view(req, pk=str(pk)) if pk is not None else view(req)


def body(client, amount, allocations=(), **extra):
    return {"client": str(client.id), "currency": "USD", "amount": str(amount),
            "allocations": [{"invoice": str(i.id), "amount": str(a)} for i, a in allocations], **extra}


def test_one_receipt_pays_several_invoices_and_the_rest_is_credit():
    tenant = make_tenant("t_rct_split")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        a, b = make_invoice(client, "100"), make_invoice(client, "250")
        resp = call("create", "post", finance, tenant,
                    body(client, 400, [(a, 100), (b, 200)], payment_method="bank", reference="TXN-1"))
        assert resp.status_code == 201, resp.data
        year = current_year()
        assert resp.data["receipt_number"] == f"RCT-{year}-0001"
        assert D(resp.data["unallocated"]) == D("100")
        assert {x["invoice_number"]: D(x["amount"]) for x in resp.data["allocations"]} == {
            a.invoice_number: D("100"), b.invoice_number: D("200")}
        assert resp.data["recorded_by"]
        a.refresh_from_db(); b.refresh_from_db()
        assert (a.invoice_status, a.paid_amount) == ("paid", D("100"))
        assert (b.invoice_status, b.paid_amount) == ("partially_paid", D("200"))
        assert receipts.credit(client, "USD") == D("100")
        assert receipts.credit(client, "TZS") == D("0")


def test_splits_are_checked_against_the_receipt_the_invoice_and_the_client():
    tenant = make_tenant("t_rct_checks")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        other = Client.objects.create(name="Zed")
        mine = make_invoice(client, "100")
        theirs = make_invoice(other, "100")
        tzs = make_invoice(client, "100", currency="TZS")
        cancelled = make_invoice(client, "100", invoice_status="cancelled")

        def refused(data):
            resp = call("create", "post", finance, tenant, data)
            assert resp.status_code == 400, resp.data
            return resp.data["detail"]

        assert "more than the amount received" in refused(body(client, 50, [(mine, 80)]))
        assert "only 100.00 is outstanding" in refused(body(client, 500, [(mine, 150)]))
        for wrong in (theirs, tzs, cancelled):
            assert "not an open invoice" in refused(body(client, 500, [(wrong, 10)]))
        assert "not an open invoice" in refused({**body(client, 5), "allocations": [{"invoice": "nonsense", "amount": "1"}]})
        assert "amount received" in refused(body(client, 0))
        assert "not an amount" in refused(body(client, "abc"))
        assert "Choose the client" in refused({**body(client, 5), "client": "nope"})
        assert "Choose the currency" in refused({**body(client, 5), "currency": "EUR"})
        assert "how the money was paid" in refused(body(client, 5, payment_method="barter"))
        assert ClientReceipt.internal.count() == 0 and Payment.internal.count() == 0


def test_a_split_onto_a_trip_invoice_shows_on_the_trip():
    tenant = make_tenant("t_rct_trip")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Zed Haulage")
        trip = Trip.objects.create(client=client, origin="Dar", destination="Lusaka", currency="USD",
                                   quotation_amount=D("3000"), fx_rates={"USD": 1})
        invoice = make_invoice(client, "3000", trip=trip, invoice_type="transport")
        resp = call("create", "post", finance, tenant, body(client, 1000, [(invoice, 1000)]))
        assert resp.status_code == 201, resp.data
        assert resp.data["allocations"][0]["source"] == "transport"
        assert resp.data["allocations"][0]["ref"] == trip.reference
        tp = TripPayment.objects.get(trip=trip)
        assert (tp.amount, tp.payment_status, tp.payment_type) == (D("1000"), "confirmed", "partial")
        assert D(get_trip_financial_summary(trip)["payments_received"]) == D("1000")

        cancelled = call("cancel", "post", finance, tenant, {"reason": "Bounced"}, pk=resp.data["id"])
        assert cancelled.status_code == 200, cancelled.data
        tp.refresh_from_db()
        assert tp.payment_status == "cancelled"
        assert D(get_trip_financial_summary(trip)["payments_received"]) == D("0")


def test_credit_is_applied_oldest_receipt_first():
    tenant = make_tenant("t_rct_credit")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        older = call("create", "post", finance, tenant,
                     body(client, 60, receipt_date=str(date.today() - timedelta(days=5)))).data
        newer = call("create", "post", finance, tenant, body(client, 100)).data
        invoice = make_invoice(client, "90")

        too_much = call("apply_credit", "post", finance, tenant,
                        {"client": str(client.id), "currency": "USD",
                         "allocations": [{"invoice": str(make_invoice(client, "500").id), "amount": "200"}]})
        assert too_much.status_code == 400 and "Only 160.00 USD of credit" in too_much.data["detail"]

        resp = call("apply_credit", "post", finance, tenant,
                    {"client": str(client.id), "currency": "USD",
                     "allocations": [{"invoice": str(invoice.id), "amount": "90"}]})
        assert resp.status_code == 200, resp.data
        assert D(resp.data["credit"]) == D("70")
        invoice.refresh_from_db()
        assert invoice.invoice_status == "paid"
        by_receipt = {str(p.receipt_id): p.amount for p in Payment.objects.filter(invoice=invoice)}
        assert by_receipt == {older["id"]: D("60"), newer["id"]: D("30")}

        nothing = call("apply_credit", "post", finance, tenant,
                       {"client": str(client.id), "currency": "USD", "allocations": []})
        assert nothing.status_code == 400


def test_cancelling_a_receipt_puts_its_invoices_back():
    tenant = make_tenant("t_rct_cancel")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        full, part = make_invoice(client, "100"), make_invoice(client, "100")
        receipt = call("create", "post", finance, tenant, body(client, 200, [(full, 100), (part, 40)])).data

        no_reason = call("cancel", "post", finance, tenant, {"reason": "  "}, pk=receipt["id"])
        assert no_reason.status_code == 400

        resp = call("cancel", "post", finance, tenant, {"reason": "Recorded twice"}, pk=receipt["id"])
        assert resp.status_code == 200, resp.data
        assert resp.data["cancelled"] is True and resp.data["cancel_reason"] == "Recorded twice"
        assert D(resp.data["unallocated"]) == D("0") and resp.data["allocations"] == []
        full.refresh_from_db(); part.refresh_from_db()
        assert (full.invoice_status, full.paid_amount) == ("sent", D("0"))
        assert (part.invoice_status, part.paid_amount) == ("sent", D("0"))
        assert receipts.credit(client, "USD") == D("0")

        again = call("cancel", "post", finance, tenant, {"reason": "Again"}, pk=receipt["id"])
        assert again.status_code == 400 and "already cancelled" in again.data["detail"]
        assert call("cancel", "post", finance, tenant, {"reason": "x"}, pk=uuid.uuid4()).status_code == 404


def test_the_same_save_sent_twice_records_once():
    tenant = make_tenant("t_rct_idem")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        invoice = make_invoice(client, "100")
        headers = {"Idempotency-Key": uuid.uuid4().hex}
        first = call("create", "post", finance, tenant, body(client, 100, [(invoice, 100)]), headers=headers)
        second = call("create", "post", finance, tenant, body(client, 100, [(invoice, 100)]), headers=headers)
        assert (first.status_code, second.status_code) == (201, 200)
        assert first.data["id"] == second.data["id"]
        assert ClientReceipt.internal.count() == 1 and Payment.internal.count() == 1


def test_only_finance_records_applies_and_cancels():
    tenant = make_tenant("t_rct_perm")
    finance = make_user(tenant)
    owner = make_user(tenant, role="owner", archetype="none")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        assert call("create", "post", owner, tenant, body(client, 10)).status_code == 403
        receipt = call("create", "post", finance, tenant, body(client, 10)).data
        assert call("cancel", "post", owner, tenant, {"reason": "x"}, pk=receipt["id"]).status_code == 403
        assert call("apply_credit", "post", owner, tenant, {"client": str(client.id), "currency": "USD"}).status_code == 403
        # Reading is open to the tenant's members.
        listed = call("list", "get", owner, tenant)
        assert listed.status_code == 200 and len(listed.data["results"]) == 1
        assert call("retrieve", "get", owner, tenant, pk=receipt["id"]).status_code == 200


def test_a_split_cannot_be_changed_or_removed_as_a_plain_payment():
    tenant = make_tenant("t_rct_guard")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        invoice = make_invoice(client, "100")
        call("create", "post", finance, tenant, body(client, 100, [(invoice, 100)]))
        split = Payment.objects.get(invoice=invoice)
        factory = APIRequestFactory()
        for method, action, data in (("delete", "destroy", None), ("patch", "partial_update", {"amount": "1"})):
            req = getattr(factory, method)("/", data, format="json")
            req.tenant = tenant
            force_authenticate(req, user=finance)
            resp = PaymentViewSet.as_view({method: action})(req, pk=str(split.id))
            assert resp.status_code == 400, resp.data
            assert "Cancel the receipt instead" in str(resp.data)
        invoice.refresh_from_db()
        assert invoice.paid_amount == D("100")


def test_list_filters_and_open_invoices():
    tenant = make_tenant("t_rct_list")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Imports")
        file = ClearanceFile.objects.create(client=client, currency="USD")
        trip = Trip.objects.create(client=client, origin="Dar", destination="Lusaka", currency="USD")
        file_invoice = make_invoice(client, "100", clearance_file=file)
        trip_invoice = make_invoice(client, "100", trip=trip, invoice_type="transport",
                                    invoice_date=date.today() - timedelta(days=3))
        on_file = call("create", "post", finance, tenant, body(client, 100, [(file_invoice, 60)], reference="BANK-77")).data
        on_trip = call("create", "post", finance, tenant, body(client, 50, [(trip_invoice, 50)])).data
        unsplit = call("create", "post", finance, tenant, body(client, 20)).data
        gone = call("create", "post", finance, tenant, body(client, 5)).data
        call("cancel", "post", finance, tenant, {"reason": "Mistake"}, pk=gone["id"])

        def ids(**params):
            return {r["id"] for r in call("list", "get", finance, tenant, params).data["results"]}

        assert ids() == {on_file["id"], on_trip["id"], unsplit["id"]}
        assert ids(status="cancelled") == {gone["id"]}
        assert len(ids(status="all")) == 4
        assert ids(source="clearance") == {on_file["id"], unsplit["id"]}
        assert ids(source="transport") == {on_trip["id"], unsplit["id"]}
        assert ids(credit="true") == {on_file["id"], unsplit["id"]}
        assert ids(search="bank-77") == {on_file["id"]}
        assert ids(search="acme") == {on_file["id"], on_trip["id"], unsplit["id"]}

        open_ = call("open_invoices", "get", finance, tenant, {"client": str(client.id), "currency": "usd"}).data
        assert D(open_["credit"]) == D("60")
        # Oldest first: the trip's invoice is three days older.
        assert [(i["invoice_number"], D(i["outstanding_amount"])) for i in open_["invoices"]] == [
            (trip_invoice.invoice_number, D("50")), (file_invoice.invoice_number, D("40"))]
        assert open_["invoices"][1]["ref"] == file.file_ref and open_["invoices"][1]["source"] == "clearance"
        only_trips = call("open_invoices", "get", finance, tenant,
                          {"client": str(client.id), "currency": "USD", "source": "transport"}).data
        assert [i["ref"] for i in only_trips["invoices"]] == [trip.reference]
        assert call("open_invoices", "get", finance, tenant, {"currency": "USD"}).status_code == 400


def test_receipts_are_isolated_across_tenants():
    tenant_a = make_tenant("t_rct_iso_a")
    tenant_b = make_tenant("t_rct_iso_b")
    finance_a, finance_b = make_user(tenant_a), make_user(tenant_b)
    with schema_context(tenant_a.schema_name):
        client = Client.objects.create(name="Acme")
        invoice = make_invoice(client, "100")
        receipt = call("create", "post", finance_a, tenant_a, body(client, 100)).data
        assert call("create", "post", finance_b, tenant_a, body(client, 1)).status_code == 403
    with schema_context(tenant_b.schema_name):
        assert call("list", "get", finance_b, tenant_b).data["results"] == []
        assert call("retrieve", "get", finance_b, tenant_b, pk=receipt["id"]).status_code == 404
        assert call("cancel", "post", finance_b, tenant_b, {"reason": "x"}, pk=receipt["id"]).status_code == 404
        resp = call("create", "post", finance_b, tenant_b, body(client, 100, [(invoice, 100)]))
        assert resp.status_code == 400
        # Its own numbering starts at 1.
        own = Client.objects.create(name="Own")
        assert call("create", "post", finance_b, tenant_b, body(own, 1)).data["receipt_number"].endswith("-0001")


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_two_receipts_at_the_same_moment_cannot_overpay_an_invoice():
    tenant = make_tenant("t_rct_race")
    finance = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        invoice = make_invoice(client, "100")
    outcomes = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait()
        try:
            with schema_context(tenant.schema_name):
                try:
                    receipts.record_receipt(finance, body(client, 80, [(invoice, 80)]))
                    result = "recorded"
                except ValueError as exc:
                    result = str(exc)
                with lock:
                    outcomes.append(result)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with schema_context(tenant.schema_name):
        invoice.refresh_from_db()
        assert invoice.paid_amount == D("80")
        assert Payment.objects.filter(invoice=invoice).count() == 1
        assert ClientReceipt.internal.count() == 1
    assert sorted(o == "recorded" for o in outcomes) == [False, True]
    assert any("is outstanding" in o for o in outcomes)
