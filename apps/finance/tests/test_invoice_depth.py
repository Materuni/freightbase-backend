"""Module 5 / Phase A -- Invoice depth: concurrency-safe invoice numbering,
InvoiceLineItem recompute, send/cancel/amend lifecycle, record-payment
choke point. Matches Thosmamis's live `Invoice`/`InvoiceLineItem`/
`InvoicePayment` (`apps/finance/models/invoice.py`, read in full against
thosmamis_backend, the correct reference repo) except where rules.md
documents a deliberate deviation (dual FK instead of GFK, concurrency-safe
numbering)."""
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
from apps.directory.models import Client
from apps.finance.models import Invoice, InvoiceLineItem, Payment
from apps.finance.views.invoices import InvoiceViewSet
from apps.finance.views.invoice_line_item import InvoiceLineItemViewSet
from apps.finance.views.payments import PaymentViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_invoice(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    defaults = dict(client=client, invoice_date=date.today(), due_date=date.today() + timedelta(days=30))
    defaults.update(kwargs)
    return Invoice.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- invoice number generation ---------------------------------------------

def test_invoice_number_auto_generated_and_sequential():
    tenant = make_tenant("t_inv_number")
    with schema_context(tenant.schema_name):
        inv1 = make_invoice()
        inv2 = make_invoice()
        assert inv1.invoice_number.startswith(f"INV-{date.today().year}-")
        assert inv1.invoice_number != inv2.invoice_number


def test_invoice_number_sequence_restarts_per_tenant():
    tenant_a = make_tenant("t_inv_number_a")
    tenant_b = make_tenant("t_inv_number_b")
    with schema_context(tenant_a.schema_name):
        inv_a = make_invoice()
        assert inv_a.invoice_number.endswith("-0001")
    with schema_context(tenant_b.schema_name):
        inv_b = make_invoice()
        assert inv_b.invoice_number.endswith("-0001")


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_invoice_creation_does_not_collide_on_invoice_number():
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_inv_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")

    results = {}
    barrier = threading.Barrier(2)

    def worker(key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            inv = Invoice.objects.create(client=client, invoice_date=date.today())
            results[key] = inv.invoice_number
        connections.close_all()

    t1 = threading.Thread(target=worker, args=("t1",))
    t2 = threading.Thread(target=worker, args=("t2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert results["t1"] != results["t2"]
    with schema_context(tenant.schema_name):
        assert Invoice.objects.count() == 2


# -- InvoiceLineItem recompute ----------------------------------------------

def test_line_item_recomputes_invoice_totals():
    tenant = make_tenant("t_inv_lineitem")
    with schema_context(tenant.schema_name):
        inv = make_invoice(tax_amount=Decimal("10"))
        InvoiceLineItem.objects.create(invoice=inv, description="Freight", quantity=2, unit_price=Decimal("100"))
        InvoiceLineItem.objects.create(invoice=inv, description="Handling", quantity=1, unit_price=Decimal("50"))
        inv.refresh_from_db()
        assert inv.subtotal == Decimal("250")
        assert inv.total_amount == Decimal("260")


def test_voided_line_item_excluded_from_recompute():
    tenant = make_tenant("t_inv_lineitem_void")
    staff = make_user("inv_li_staff1", tenant)
    with schema_context(tenant.schema_name):
        inv = make_invoice()
        li = InvoiceLineItem.objects.create(invoice=inv, description="Freight", quantity=1, unit_price=Decimal("100"))
        InvoiceLineItem.objects.create(invoice=inv, description="Handling", quantity=1, unit_price=Decimal("50"))
        inv.refresh_from_db()
        assert inv.subtotal == Decimal("150")

        resp = call(InvoiceLineItemViewSet, {"delete": "destroy"}, staff, tenant, pk=li.id)
        assert resp.status_code == 204
        inv.refresh_from_db()
        assert inv.subtotal == Decimal("50")


def test_line_item_create_amends_sent_invoice():
    tenant = make_tenant("t_inv_lineitem_amend")
    staff = make_user("inv_li_staff2", tenant)
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        inv.mark_as_sent()
        assert inv.is_amended is False

        resp = call(InvoiceLineItemViewSet, {"post": "create"}, staff, tenant, data={
            "invoice": str(inv.id), "description": "Extra charge", "quantity": "1", "unit_price": "20",
        })
        assert resp.status_code == 201, resp.data
        inv.refresh_from_db()
        assert inv.is_amended is True


# -- send / cancel lifecycle -------------------------------------------------

def test_hod_can_send_draft_invoice():
    tenant = make_tenant("t_inv_send")
    hod = make_user("inv_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        inv = make_invoice()
        resp = call(InvoiceViewSet, {"post": "send"}, hod, tenant, pk=inv.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["invoice_status"] == "sent"


def test_regular_staff_cannot_send_invoice():
    tenant = make_tenant("t_inv_send_denied")
    staff = make_user("inv_staff1", tenant)
    with schema_context(tenant.schema_name):
        inv = make_invoice()
        resp = call(InvoiceViewSet, {"post": "send"}, staff, tenant, pk=inv.id)
        assert resp.status_code == 403


def test_sending_already_sent_invoice_is_a_noop():
    tenant = make_tenant("t_inv_send_noop")
    hod = make_user("inv_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        inv = make_invoice()
        inv.mark_as_sent()
        first_sent_date = inv.sent_date
        resp = call(InvoiceViewSet, {"post": "send"}, hod, tenant, pk=inv.id)
        assert resp.status_code == 200
        inv.refresh_from_db()
        assert inv.sent_date == first_sent_date


def test_hod_can_cancel_invoice():
    tenant = make_tenant("t_inv_cancel")
    hod = make_user("inv_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        inv = make_invoice()
        resp = call(InvoiceViewSet, {"post": "cancel"}, hod, tenant, pk=inv.id, data={"reason": "Duplicate"})
        assert resp.status_code == 200, resp.data
        assert resp.data["invoice_status"] == "cancelled"
        assert resp.data["cancellation_reason"] == "Duplicate"


# -- record-payment / status derivation --------------------------------------

def test_finance_can_record_payment_marks_partially_paid_then_paid():
    tenant = make_tenant("t_inv_pay")
    finance_user = make_user("inv_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        resp1 = call(InvoiceViewSet, {"post": "record_payment"}, finance_user, tenant, pk=inv.id, data={"amount": "40"})
        assert resp1.status_code == 200, resp1.data
        assert resp1.data["invoice_status"] == "partially_paid"

        resp2 = call(InvoiceViewSet, {"post": "record_payment"}, finance_user, tenant, pk=inv.id, data={"amount": "60"})
        assert resp2.status_code == 200, resp2.data
        assert resp2.data["invoice_status"] == "paid"
        assert Decimal(resp2.data["paid_amount"]) == Decimal("100")


def test_owner_hod_cannot_record_payment():
    tenant = make_tenant("t_inv_pay_denied")
    hod = make_user("inv_hod4", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        resp = call(InvoiceViewSet, {"post": "record_payment"}, hod, tenant, pk=inv.id, data={"amount": "40"})
        assert resp.status_code == 403


def test_cannot_record_negative_or_zero_payment():
    tenant = make_tenant("t_inv_pay_invalid")
    finance_user = make_user("inv_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        resp = call(InvoiceViewSet, {"post": "record_payment"}, finance_user, tenant, pk=inv.id, data={"amount": "0"})
        assert resp.status_code == 400


def test_cannot_record_payment_against_cancelled_invoice():
    tenant = make_tenant("t_inv_pay_cancelled")
    hod = make_user("inv_hod5", tenant, archetype="hod")
    finance_user = make_user("inv_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        inv.cancel(user=hod, reason="test")
        resp = call(InvoiceViewSet, {"post": "record_payment"}, finance_user, tenant, pk=inv.id, data={"amount": "40"})
        assert resp.status_code == 400


def test_deleting_payment_recomputes_invoice_status():
    tenant = make_tenant("t_inv_pay_delete")
    finance_user = make_user("inv_fin4", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        inv = make_invoice(total_amount=Decimal("100"))
        payment = inv.record_payment(amount=Decimal("100"))
        inv.refresh_from_db()
        assert inv.invoice_status == "paid"

        resp = call(PaymentViewSet, {"delete": "destroy"}, finance_user, tenant, pk=payment.id)
        assert resp.status_code == 204
        inv.refresh_from_db()
        # Money recorded on a draft issued it (the client had the invoice), so
        # it stays sent -- owing again -- once that payment is removed.
        assert inv.invoice_status == "sent"
        assert inv.paid_amount == Decimal("0")


# -- cross-tenant isolation ---------------------------------------------------

def test_invoices_isolated_across_tenants():
    tenant_a = make_tenant("t_inv_iso_a")
    tenant_b = make_tenant("t_inv_iso_b")
    with schema_context(tenant_a.schema_name):
        make_invoice()
        assert Invoice.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert Invoice.objects.count() == 0
