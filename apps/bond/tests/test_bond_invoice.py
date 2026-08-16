"""Module 7 / Phase A -- bond financial layer: cycle-based invoicing and a
real, working payment-recording path (Thosmamis's own BondPaymentHistory
has no API create path at all -- see rules.md's 2026-08-12 decision).
Matches Thosmamis's live BondInvoiceService date math exactly (read in
full against thosmamis_backend, the correct reference repo)."""
import threading
import uuid
from datetime import date
from decimal import Decimal

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.bond.models import BondInvoice, ChassisUnit, InBondFile
from apps.bond.services.invoice_service import BondInvoiceService
from apps.bond.views.inbond import InBondFileViewSet
from apps.bond.views.invoice import BondInvoiceViewSet
from apps.directory.models import Client
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_bond(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Bond Client")
    defaults = dict(client=client, agency_fee=Decimal("50"))
    defaults.update(kwargs)
    return InBondFile.objects.create(**defaults)


def make_chassis(bond, n=1, **kwargs):
    return [ChassisUnit.objects.create(inbond_file=bond, chassis_number=f"CH-{i}", **kwargs) for i in range(n)]


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- cycle math --------------------------------------------------------------

def test_current_cycle_before_anchor_day_rolls_back_a_month():
    start, end = BondInvoiceService.current_cycle(date(2026, 5, 4), today=date(2026, 6, 2))
    assert start == date(2026, 5, 4)
    assert end == date(2026, 6, 3)


def test_current_cycle_on_or_after_anchor_day_uses_this_month():
    start, end = BondInvoiceService.current_cycle(date(2026, 5, 4), today=date(2026, 6, 4))
    assert start == date(2026, 6, 4)
    assert end == date(2026, 7, 3)


def test_current_cycle_clamps_short_months():
    # Anchor day 31 -- this month (Feb, 28 days) clamps the anchor to the
    # 28th before rolling back a month, so the previous cycle's start is
    # also clamped (Jan 28, not 31) -- the clamp is against the *current*
    # month at each step, not preserved from the original anchor.
    start, end = BondInvoiceService.current_cycle(date(2026, 1, 31), today=date(2026, 2, 15))
    assert start == date(2026, 1, 28)
    assert end == date(2026, 2, 27)


# -- due-state detection ------------------------------------------------------

def test_due_state_false_without_transportation_date():
    tenant = make_tenant("t_bi_due_no_date")
    with schema_context(tenant.schema_name):
        bond = make_bond()
        state = BondInvoiceService.get_due_state(bond)
        assert state["is_invoice_due"] is False


def test_due_state_false_before_transportation_date():
    tenant = make_tenant("t_bi_due_early")
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 12, 1))
        state = BondInvoiceService.get_due_state(bond, today=date(2026, 6, 1))
        assert state["is_invoice_due"] is False


def test_due_state_true_with_uncleared_chassis_and_no_invoice():
    tenant = make_tenant("t_bi_due_true")
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=3)
        state = BondInvoiceService.get_due_state(bond, today=date(2026, 6, 1))
        assert state["is_invoice_due"] is True
        assert state["uncleared_units"] == 3


def test_due_state_false_when_all_chassis_cleared():
    tenant = make_tenant("t_bi_due_cleared")
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=2, cleared=True)
        state = BondInvoiceService.get_due_state(bond, today=date(2026, 6, 1))
        assert state["is_invoice_due"] is False


# -- generation ---------------------------------------------------------------

def test_generate_due_cycle_invoice_computes_amount_from_agency_fee():
    tenant = make_tenant("t_bi_gen_amount")
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("25"))
        make_chassis(bond, n=4)
        invoice, created = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        assert created is True
        assert invoice.amount == Decimal("100.00")
        assert invoice.number_of_units == 4


def test_generate_due_cycle_invoice_idempotent_for_same_cycle():
    tenant = make_tenant("t_bi_gen_idempotent")
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=2)
        # Both calls must land in the same billing cycle (anchor day 4 means
        # the cycle runs 2026-05-04..2026-06-03) to actually test idempotency
        # -- June 15 would already be the *next* cycle.
        first, created1 = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        second, created2 = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 2))
        assert created1 is True
        assert created2 is False
        assert first.id == second.id
        assert BondInvoice.objects.filter(inbond_file=bond).count() == 1


def test_generate_due_for_all_bonds_only_creates_for_eligible_bonds():
    tenant = make_tenant("t_bi_gen_all")
    with schema_context(tenant.schema_name):
        due_bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(due_bond, n=1)
        no_date_bond = make_bond()
        closed_bond = make_bond(bond_transportation_date=date(2026, 5, 4), close_status="closed")
        make_chassis(closed_bond, n=1)

        created_count = BondInvoiceService.generate_due_for_all_bonds(today=date(2026, 6, 1))
        assert created_count == 1
        assert BondInvoice.objects.filter(inbond_file=due_bond).exists()
        assert not BondInvoice.objects.filter(inbond_file=no_date_bond).exists()
        assert not BondInvoice.objects.filter(inbond_file=closed_bond).exists()


def test_generate_due_invoice_view_action():
    tenant = make_tenant("t_bi_view_generate")
    staff = make_user("bi_gen_staff", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=2)
        resp = call(InBondFileViewSet, {"post": "generate_due_invoice"}, staff, tenant, pk=bond.id)
        assert resp.status_code == 201, resp.data
        assert resp.data["created"] is True


# -- payment application ------------------------------------------------------

def test_record_payment_partial_then_full_updates_status():
    tenant = make_tenant("t_bi_pay_partial")
    staff = make_user("bi_pay_staff1", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("100"))
        make_chassis(bond, n=1)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))

        invoice.record_payment(amount_paid=Decimal("40"), processed_by=staff)
        invoice.refresh_from_db()
        assert invoice.payment_status == "partially_paid"

        invoice.record_payment(amount_paid=Decimal("60"), processed_by=staff)
        invoice.refresh_from_db()
        assert invoice.payment_status == "paid"
        assert invoice.payments.count() == 2


def test_record_payment_rejects_non_positive_amount():
    tenant = make_tenant("t_bi_pay_invalid")
    staff = make_user("bi_pay_staff2", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=1)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        with pytest.raises(ValueError):
            invoice.record_payment(amount_paid=Decimal("0"), processed_by=staff)


def test_record_payment_rejects_overpayment():
    tenant = make_tenant("t_bi_pay_over")
    staff = make_user("bi_pay_staff3", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("50"))
        make_chassis(bond, n=1)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        with pytest.raises(ValueError, match="exceed"):
            invoice.record_payment(amount_paid=Decimal("999"), processed_by=staff)


def test_record_payment_links_chassis_units():
    tenant = make_tenant("t_bi_pay_chassis")
    staff = make_user("bi_pay_staff4", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("50"))
        chassis = make_chassis(bond, n=2)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        payment = invoice.record_payment(amount_paid=Decimal("100"), processed_by=staff, chassis_units=chassis)
        assert set(payment.chassis_units.values_list("id", flat=True)) == {c.id for c in chassis}


def test_add_payment_view_action():
    tenant = make_tenant("t_bi_view_payment")
    staff = make_user("bi_view_pay_staff", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("50"))
        make_chassis(bond, n=1)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))

        resp = call(BondInvoiceViewSet, {"post": "add_payment"}, staff, tenant, pk=invoice.id, data={
            "amount_paid": "50", "payment_method": "cash",
        })
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"


def test_add_payment_view_action_rejects_overpayment():
    tenant = make_tenant("t_bi_view_over")
    staff = make_user("bi_view_over_staff", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4), agency_fee=Decimal("50"))
        make_chassis(bond, n=1)
        invoice, _ = BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))

        resp = call(BondInvoiceViewSet, {"post": "add_payment"}, staff, tenant, pk=invoice.id, data={
            "amount_paid": "999",
        })
        assert resp.status_code == 400


# -- concurrency ---------------------------------------------------------------

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_invoice_creation_does_not_collide_on_invoice_number():
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_bi_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        client = Client.objects.create(name=f"Concurrent Client {suffix}")

    results = {}
    barrier = threading.Barrier(2)

    def worker(key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            bond = InBondFile.objects.create(client=client, agency_fee=Decimal("10"))
            invoice = BondInvoice.objects.create(
                inbond_file=bond, invoice_date=date(2026, 6, 1),
                cycle_start=date(2026, 6, 1), cycle_end=date(2026, 6, 30), amount=Decimal("10"),
            )
            results[key] = invoice.invoice_number
        connections.close_all()

    t1 = threading.Thread(target=worker, args=("t1",))
    t2 = threading.Thread(target=worker, args=("t2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert results["t1"] != results["t2"]
    with schema_context(tenant.schema_name):
        assert BondInvoice.objects.count() == 2


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_payments_never_exceed_invoice_amount():
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_bi_pay_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        client = Client.objects.create(name=f"Concurrent Pay Client {suffix}")
        user = User.objects.create_user(username=f"bi_conc_pay_{suffix}", email=f"bi_conc_pay_{suffix}@example.com", password="x")
        Membership.objects.create(user=user, tenant=tenant, role="staff", status="active")
        bond = InBondFile.objects.create(client=client, agency_fee=Decimal("10"))
        invoice = BondInvoice.objects.create(
            inbond_file=bond, invoice_date=date(2026, 6, 1),
            cycle_start=date(2026, 6, 1), cycle_end=date(2026, 6, 30), amount=Decimal("100"),
        )

    errors = []
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait()
        with schema_context(tenant.schema_name):
            inv = BondInvoice.objects.get(pk=invoice.id)
            try:
                inv.record_payment(amount_paid=Decimal("70"), processed_by=user)
            except ValueError as e:
                errors.append(str(e))
        connections.close_all()

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(errors) == 1
    with schema_context(tenant.schema_name):
        from django.db.models import Sum
        total_paid = BondInvoice.objects.get(pk=invoice.id).payments.aggregate(s=Sum("amount_paid"))["s"]
        assert total_paid == Decimal("70.00")


# -- cross-tenant isolation ---------------------------------------------------

def test_bond_invoices_isolated_across_tenants():
    tenant_a = make_tenant("t_bi_iso_a")
    tenant_b = make_tenant("t_bi_iso_b")
    with schema_context(tenant_a.schema_name):
        bond = make_bond(bond_transportation_date=date(2026, 5, 4))
        make_chassis(bond, n=1)
        BondInvoiceService.generate_due_cycle_invoice(bond, today=date(2026, 6, 1))
        assert BondInvoice.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert BondInvoice.objects.count() == 0
        assert InBondFile.objects.count() == 0
